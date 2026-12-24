package api

import (
	"bytes"
	"context"
	"crypto/tls"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"net"
	"net/http"
	"net/netip"
	"net/url"
	"regexp"
	"strings"
	"time"
)

var (
	blockedHostnames = map[string]struct{}{
		"localhost":                {},
		"localhost.localdomain":    {},
		"metadata.google.internal": {},
		"metadata":                 {},
	}
	headerControlRe = regexp.MustCompile(`[\x00-\x1f\x7f]+`)

	// Global allocations carved out of 2001::/23 (matching Python 3.13 ipaddress.is_global).
	globalExemptPrefixes = []netip.Prefix{
		netip.MustParsePrefix("2001:1::1/128"),
		netip.MustParsePrefix("2001:1::2/128"),
		netip.MustParsePrefix("2001:3::/32"),
		netip.MustParsePrefix("2001:4:112::/48"),
		netip.MustParsePrefix("2001:20::/28"),
		netip.MustParsePrefix("2001:30::/28"),
	}

	// Special-use non-global prefixes that netip.Addr.IsGlobalUnicast does not reject on its own.
	disallowedPrefixes = []netip.Prefix{
		netip.MustParsePrefix("0.0.0.0/8"),       // RFC 1122 "this network"
		netip.MustParsePrefix("100.64.0.0/10"),   // RFC 6598 CGNAT
		netip.MustParsePrefix("192.0.0.0/24"),    // RFC 6890 IETF protocol assignments
		netip.MustParsePrefix("192.0.2.0/24"),    // TEST-NET-1
		netip.MustParsePrefix("192.88.99.0/24"),  // RFC 7526 deprecated 6to4 relay anycast
		netip.MustParsePrefix("198.18.0.0/15"),   // Benchmarking
		netip.MustParsePrefix("198.51.100.0/24"), // TEST-NET-2
		netip.MustParsePrefix("203.0.113.0/24"),  // TEST-NET-3
		netip.MustParsePrefix("240.0.0.0/4"),     // Reserved
		netip.MustParsePrefix("255.255.255.255/32"),
		netip.MustParsePrefix("::/8"),          // RFC 4291 reserved by IETF (covers ::/96, ::ffff:0:0:0/96, 64:ff9b::/96, 64:ff9b:1::/48)
		netip.MustParsePrefix("100::/64"),      // Discard-only
		netip.MustParsePrefix("2001::/23"),     // IETF protocol assignments (exemptions above)
		netip.MustParsePrefix("2001:db8::/32"), // Documentation
		netip.MustParsePrefix("2002::/16"),     // RFC 3056 6to4
		netip.MustParsePrefix("3fff::/20"),     // RFC 9637 documentation
		netip.MustParsePrefix("fec0::/10"),     // RFC 3879 deprecated site-local
	}

	// ErrWebhookRedirectDisabled is returned when a webhook endpoint responds with a 3xx redirect.
	ErrWebhookRedirectDisabled = errors.New("HTTP redirects are disabled for webhook delivery")
)

// LookupIPFunc resolves a hostname to IP addresses (injectable for tests).
type LookupIPFunc func(ctx context.Context, host string) ([]netip.Addr, error)

// WebhookDoFunc sends a prepared HTTP request using a pre-validated pinned IP (injectable for tests).
type WebhookDoFunc func(req *http.Request, pinnedIP string) (*http.Response, error)

func defaultLookupIP(ctx context.Context, host string) ([]netip.Addr, error) {
	return net.DefaultResolver.LookupNetIP(ctx, "ip", host)
}

func stripHeaderControls(value string) string {
	return strings.TrimSpace(headerControlRe.ReplaceAllString(value, " "))
}

// IsDisallowedWebhookIP reports whether ipStr is invalid or not a globally routable unicast address.
func IsDisallowedWebhookIP(ipStr string) bool {
	addr, err := netip.ParseAddr(ipStr)
	if err != nil {
		return true
	}
	return isDisallowedAddr(addr)
}

func isDisallowedAddr(addr netip.Addr) bool {
	if !addr.IsValid() || addr.Zone() != "" {
		return true
	}
	addr = addr.Unmap()
	if !addr.IsGlobalUnicast() || addr.IsPrivate() ||
		addr.IsLoopback() || addr.IsLinkLocalUnicast() || addr.IsLinkLocalMulticast() ||
		addr.IsMulticast() || addr.IsInterfaceLocalMulticast() || addr.IsUnspecified() {
		return true
	}
	for _, exempt := range globalExemptPrefixes {
		if exempt.Contains(addr) {
			return false
		}
	}
	for _, p := range disallowedPrefixes {
		if p.Contains(addr) {
			return true
		}
	}
	return false
}

// ResolveAndValidateWebhookURL checks SSRF invariants and returns (normalizedURL, host, pinnedIP).
func ResolveAndValidateWebhookURL(ctx context.Context, rawURL string, lookup LookupIPFunc) (string, string, string, bool) {
	if lookup == nil {
		lookup = defaultLookupIP
	}
	cleaned := strings.TrimSpace(rawURL)
	if cleaned == "" {
		return "", "", "", false
	}
	parsed, err := url.Parse(cleaned)
	if err != nil || strings.ToLower(parsed.Scheme) != "https" {
		return "", "", "", false
	}
	if parsed.User != nil {
		return "", "", "", false
	}
	rawHost := strings.ToLower(parsed.Hostname())
	if rawHost == "" || strings.Contains(rawHost, "%") {
		return "", "", "", false
	}
	host := strings.TrimRight(rawHost, ".")
	if host == "" {
		return "", "", "", false
	}
	if port := parsed.Port(); port != "" && port != "443" {
		return "", "", "", false
	}
	if _, blocked := blockedHostnames[host]; blocked || strings.HasSuffix(host, ".local") || strings.HasSuffix(host, ".internal") {
		return "", "", "", false
	}

	if addr, err := netip.ParseAddr(host); err == nil {
		if isDisallowedAddr(addr) {
			return "", "", "", false
		}
		return cleaned, host, addr.Unmap().String(), true
	}

	addrs, err := lookup(ctx, host)
	if err != nil || len(addrs) == 0 {
		return "", "", "", false
	}
	pinned := ""
	for _, addr := range addrs {
		if isDisallowedAddr(addr) {
			return "", "", "", false
		}
		if pinned == "" {
			pinned = addr.Unmap().String()
		}
	}
	if pinned == "" {
		return "", "", "", false
	}
	return cleaned, host, pinned, true
}

// ValidateWebhookURL returns (normalizedURL, host, ok).
func ValidateWebhookURL(ctx context.Context, rawURL string, lookup LookupIPFunc) (string, string, bool) {
	u, h, _, ok := ResolveAndValidateWebhookURL(ctx, rawURL, lookup)
	return u, h, ok
}

// DefaultWebhookClient builds an http.Client pinned to pinnedIP with TLS SNI preserved,
// proxies disabled, and all redirects refused.
func DefaultWebhookClient(host, pinnedIP string, timeout time.Duration) *http.Client {
	dialer := &net.Dialer{Timeout: timeout}
	transport := &http.Transport{
		Proxy: nil,
		DialContext: func(ctx context.Context, network, _ string) (net.Conn, error) {
			return dialer.DialContext(ctx, network, net.JoinHostPort(pinnedIP, "443"))
		},
		TLSClientConfig: &tls.Config{
			MinVersion: tls.VersionTLS12,
			ServerName: host,
		},
		DisableKeepAlives: true,
	}
	return &http.Client{
		Timeout:   timeout,
		Transport: transport,
		CheckRedirect: func(_ *http.Request, _ []*http.Request) error {
			return ErrWebhookRedirectDisabled
		},
	}
}

// SendAccessRequestNotification delivers a best-effort Discord, Slack, or ntfy webhook alert.
func SendAccessRequestNotification(
	ctx context.Context,
	webhookURL, webhookToken, email, name, note, appURL string,
	lookup LookupIPFunc,
	doReq WebhookDoFunc,
) bool {
	if strings.TrimSpace(webhookURL) == "" {
		return false
	}
	sendCtx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()

	safeURL, host, pinnedIP, ok := ResolveAndValidateWebhookURL(sendCtx, webhookURL, lookup)
	if !ok {
		slog.Warn("Skipping access request webhook: URL failed safety validation")
		return false
	}
	parsed, err := url.Parse(safeURL)
	if err != nil {
		return false
	}

	who := email
	if name != "" {
		who = fmt.Sprintf("%s (%s)", name, email)
	}
	lines := []string{"New access request from " + who}
	if note != "" {
		lines = append(lines, fmt.Sprintf("Note: \"%s\"", note))
	}
	if appURL != "" {
		lines = append(lines, "Review in Connections: "+appURL)
	}
	message := strings.Join(lines, "\n")

	var body []byte
	headers := map[string]string{"User-Agent": "Connections-App/1.0"}

	switch {
	case (host == "discord.com" || host == "discordapp.com") && strings.HasPrefix(parsed.Path, "/api/webhooks/"):
		body, _ = json.Marshal(map[string]any{
			"content":          message,
			"allowed_mentions": map[string]any{"parse": []string{}},
		})
		headers["Content-Type"] = "application/json"
	case host == "hooks.slack.com" && strings.HasPrefix(parsed.Path, "/services/"):
		body, _ = json.Marshal(map[string]any{"text": message})
		headers["Content-Type"] = "application/json"
	default:
		body = []byte(message)
		headers["Content-Type"] = "text/plain; charset=utf-8"
		headers["Title"] = stripHeaderControls("Connections: Access Request")
		headers["Tags"] = "key,bust_in_silhouette"
		if strings.HasPrefix(strings.ToLower(appURL), "https://") {
			headers["Click"] = stripHeaderControls(appURL)
		}
		if strings.TrimSpace(webhookToken) != "" {
			headers["Authorization"] = "Bearer " + stripHeaderControls(webhookToken)
		}
	}

	req, err := http.NewRequestWithContext(sendCtx, http.MethodPost, safeURL, bytes.NewReader(body))
	if err != nil {
		return false
	}
	for k, v := range headers {
		req.Header.Set(k, v)
	}

	if doReq == nil {
		client := DefaultWebhookClient(host, pinnedIP, 5*time.Second)
		doReq = func(r *http.Request, _ string) (*http.Response, error) {
			return client.Do(r)
		}
	}

	resp, err := doReq(req, pinnedIP)
	if resp != nil && resp.Body != nil {
		defer resp.Body.Close()
	}
	if err != nil {
		logErr := err
		var urlErr *url.Error
		for errors.As(logErr, &urlErr) && urlErr.Err != nil {
			logErr = urlErr.Err
		}
		slog.Warn("Failed to deliver access request notification", "host", host, "error", logErr)
		return false
	}
	if resp == nil {
		return false
	}

	if resp.StatusCode >= 200 && resp.StatusCode < 300 {
		slog.Info("Sent access request notification", "host", host, "status", resp.StatusCode)
		return true
	}
	preview, _ := io.ReadAll(io.LimitReader(resp.Body, 300))
	slog.Warn("Failed to deliver access request notification",
		"host", host,
		"status", resp.StatusCode,
		"preview", stripHeaderControls(string(preview)),
	)
	return false
}
