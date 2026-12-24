package api

import (
	"context"
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"net/http"
	"strings"
	"sync"
	"time"

	"cloud.google.com/go/firestore"
	"github.com/walkernr/connections/backend-go/internal/schemas"
	"github.com/walkernr/connections/backend-go/internal/settings"
	"google.golang.org/api/idtoken"
	"google.golang.org/api/option"
)

const (
	ProdSessionCookieName  = "__Host-connections_session"
	LocalSessionCookieName = "connections_session"
	ProdCSRFCookieName     = "__Host-connections_csrf"
	LocalCSRFCookieName    = "connections_csrf"
	CSRFHeaderName         = "x-csrf-token"

	accessRequestTokenPrefix = "req."
	accessRequestPurpose     = "access_request"
)

var (
	sharedGoogleHTTPClient = &http.Client{
		Timeout: 5 * time.Second,
		CheckRedirect: func(_ *http.Request, _ []*http.Request) error {
			return errors.New("HTTP redirects are disabled for Google ID token verification")
		},
	}
	googleValidatorMu sync.Mutex
	googleValidator   *idtoken.Validator
)

func getGoogleValidator() (*idtoken.Validator, error) {
	googleValidatorMu.Lock()
	defer googleValidatorMu.Unlock()
	if googleValidator != nil {
		return googleValidator, nil
	}
	v, err := idtoken.NewValidator(context.Background(), option.WithHTTPClient(sharedGoogleHTTPClient))
	if err != nil {
		return nil, err
	}
	googleValidator = v
	return googleValidator, nil
}

// GoogleIdentity represents a verified Google Sign-In user.
type GoogleIdentity struct {
	Email string
	Name  string
}

// SessionClaims holds verified HMAC session token claims.
type SessionClaims struct {
	Email string
	IAT   float64
	EXP   float64
}

// GoogleTokenVerifier abstracts Google ID token validation for testing.
type GoogleTokenVerifier func(ctx context.Context, credential, clientID string) (GoogleIdentity, error)

func emailHash(email string) string {
	sum := sha256.Sum256([]byte(NormalizeEmail(email)))
	return hex.EncodeToString(sum[:])[:32]
}

// IsAuthRequired defaults to fail-closed (true whenever DEPLOYMENT_ENV != "local").
func IsAuthRequired(cfg *settings.Settings) bool {
	if cfg.AuthRequired != nil {
		return *cfg.AuthRequired
	}
	return strings.ToLower(strings.TrimSpace(cfg.DeploymentEnv)) != "local"
}

// IsSecureCookieEnv defaults to true whenever DEPLOYMENT_ENV != "local".
func IsSecureCookieEnv(cfg *settings.Settings) bool {
	if cfg.CookieSecure != nil {
		return *cfg.CookieSecure
	}
	return strings.ToLower(strings.TrimSpace(cfg.DeploymentEnv)) != "local"
}

// GetSessionCookieName returns __Host-connections_session in secure envs, else connections_session.
func GetSessionCookieName(cfg *settings.Settings) string {
	if IsSecureCookieEnv(cfg) {
		return ProdSessionCookieName
	}
	return LocalSessionCookieName
}

// GetCSRFCookieName returns __Host-connections_csrf in secure envs, else connections_csrf.
func GetCSRFCookieName(cfg *settings.Settings) string {
	if IsSecureCookieEnv(cfg) {
		return ProdCSRFCookieName
	}
	return LocalCSRFCookieName
}

// GetNormalizedAdminEmails returns the lowercased set of configured admin emails.
func GetNormalizedAdminEmails(cfg *settings.Settings) map[string]struct{} {
	out := make(map[string]struct{}, len(cfg.AdminEmails))
	for _, e := range cfg.AdminEmails {
		if norm := NormalizeEmail(e); norm != "" {
			out[norm] = struct{}{}
		}
	}
	return out
}

// IsAdminEmail reports whether email is an admin (always true in local unauthenticated mode).
func IsAdminEmail(email string, cfg *settings.Settings) bool {
	if !IsAuthRequired(cfg) {
		return true
	}
	norm := NormalizeEmail(email)
	if norm == "" {
		return false
	}
	_, ok := GetNormalizedAdminEmails(cfg)[norm]
	return ok
}

func isASCII(s string) bool {
	for i := 0; i < len(s); i++ {
		if s[i] >= 0x80 {
			return false
		}
	}
	return true
}

func b64URLEncode(data []byte) string {
	return base64.RawURLEncoding.EncodeToString(data)
}

func b64URLDecode(data string) ([]byte, error) {
	return base64.RawURLEncoding.DecodeString(strings.TrimRight(data, "="))
}

func computeHMAC(secret, input string) string {
	mac := hmac.New(sha256.New, []byte(secret))
	_, _ = mac.Write([]byte(input))
	return b64URLEncode(mac.Sum(nil))
}

// CreateSessionToken emits an HMAC-SHA256 session token cross-verifiable with Python auth.py.
func CreateSessionToken(email, secret string, ttlSeconds int) (string, error) {
	if secret == "" {
		return "", fmt.Errorf("SESSION_SECRET must not be empty")
	}
	now := time.Now().Unix()
	payload := map[string]any{
		"email": NormalizeEmail(email),
		"iat":   now,
		"exp":   now + int64(ttlSeconds),
	}
	raw, err := json.Marshal(payload)
	if err != nil {
		return "", err
	}
	payloadB64 := b64URLEncode(raw)
	sigB64 := computeHMAC(secret, payloadB64)
	return payloadB64 + "." + sigB64, nil
}

// VerifySessionClaims validates a session token's signature, shape, absence of purpose, and expiration.
func VerifySessionClaims(token, secret string) *SessionClaims {
	if token == "" || secret == "" || !strings.Contains(token, ".") || !isASCII(token) {
		return nil
	}
	if strings.HasPrefix(token, accessRequestTokenPrefix) {
		return nil
	}
	parts := strings.Split(token, ".")
	if len(parts) != 2 {
		return nil
	}
	payloadB64, sigB64 := parts[0], parts[1]
	expectedSig := computeHMAC(secret, payloadB64)
	if !hmac.Equal([]byte(sigB64), []byte(expectedSig)) {
		return nil
	}
	decoded, err := b64URLDecode(payloadB64)
	if err != nil {
		return nil
	}
	var payload map[string]any
	if err := json.Unmarshal(decoded, &payload); err != nil || payload == nil {
		return nil
	}
	if purpose, exists := payload["purpose"]; exists && purpose != nil {
		return nil
	}
	email, ok := payload["email"].(string)
	if !ok {
		return nil
	}
	exp, ok := payload["exp"].(float64)
	if !ok {
		return nil
	}
	iat := 0.0
	if rawIAT, exists := payload["iat"]; exists {
		f, ok := rawIAT.(float64)
		if !ok {
			return nil
		}
		iat = f
	}
	now := float64(time.Now().UnixNano()) / 1e9
	if now >= exp {
		return nil
	}
	norm := NormalizeEmail(email)
	if norm == "" {
		return nil
	}
	return &SessionClaims{Email: norm, IAT: iat, EXP: exp}
}

// VerifySessionToken returns the verified email or empty string if invalid/expired.
func VerifySessionToken(token, secret string) string {
	claims := VerifySessionClaims(token, secret)
	if claims == nil {
		return ""
	}
	return claims.Email
}

// CreateAccessRequestToken creates a short-lived signed "req." token bound to purpose="access_request".
func CreateAccessRequestToken(email, name, secret string, ttlSeconds int) (string, error) {
	if secret == "" {
		return "", fmt.Errorf("SESSION_SECRET must not be empty")
	}
	trimmedName := strings.TrimSpace(name)
	if runes := []rune(trimmedName); len(runes) > 120 {
		trimmedName = string(runes[:120])
	}
	now := time.Now().Unix()
	payload := map[string]any{
		"purpose": accessRequestPurpose,
		"email":   NormalizeEmail(email),
		"name":    trimmedName,
		"iat":     now,
		"exp":     now + int64(ttlSeconds),
	}
	raw, err := json.Marshal(payload)
	if err != nil {
		return "", err
	}
	payloadB64 := b64URLEncode(raw)
	signingInput := accessRequestTokenPrefix + payloadB64
	sigB64 := computeHMAC(secret, signingInput)
	return signingInput + "." + sigB64, nil
}

// VerifyAccessRequestToken validates a signed "req." access request token.
func VerifyAccessRequestToken(token, secret string) *GoogleIdentity {
	if token == "" || secret == "" || !isASCII(token) || !strings.HasPrefix(token, accessRequestTokenPrefix) {
		return nil
	}
	body := strings.TrimPrefix(token, accessRequestTokenPrefix)
	parts := strings.Split(body, ".")
	if len(parts) != 2 {
		return nil
	}
	payloadB64, sigB64 := parts[0], parts[1]
	signingInput := accessRequestTokenPrefix + payloadB64
	expectedSig := computeHMAC(secret, signingInput)
	if !hmac.Equal([]byte(sigB64), []byte(expectedSig)) {
		return nil
	}
	decoded, err := b64URLDecode(payloadB64)
	if err != nil {
		return nil
	}
	var payload map[string]any
	if err := json.Unmarshal(decoded, &payload); err != nil || payload == nil {
		return nil
	}
	if payload["purpose"] != accessRequestPurpose {
		return nil
	}
	email, ok := payload["email"].(string)
	if !ok {
		return nil
	}
	name := ""
	if rawName, exists := payload["name"]; exists {
		s, ok := rawName.(string)
		if !ok {
			return nil
		}
		name = s
	}
	exp, ok := payload["exp"].(float64)
	if !ok {
		return nil
	}
	now := float64(time.Now().UnixNano()) / 1e9
	if now >= exp {
		return nil
	}
	norm := NormalizeEmail(email)
	if norm == "" {
		return nil
	}
	return &GoogleIdentity{Email: norm, Name: strings.TrimSpace(name)}
}

// GenerateCSRFToken returns 32 cryptographically random bytes encoded as base64url (no padding).
func GenerateCSRFToken() (string, error) {
	buf := make([]byte, 32)
	if _, err := rand.Read(buf); err != nil {
		return "", err
	}
	return b64URLEncode(buf), nil
}

func hasJWTShape(credential string) bool {
	if credential == "" || len(credential) > 8192 || !isASCII(credential) {
		return false
	}
	parts := strings.Split(credential, ".")
	return len(parts) == 3 && parts[0] != "" && parts[1] != "" && parts[2] != ""
}

// VerifyGoogleIDToken verifies a Google OAuth 2.0 ID token against clientID using Google's JWKS.
func VerifyGoogleIDToken(ctx context.Context, credential, clientID string) (GoogleIdentity, error) {
	if strings.TrimSpace(clientID) == "" {
		return GoogleIdentity{}, fmt.Errorf("Google OAuth client ID must not be empty")
	}
	if !hasJWTShape(credential) {
		return GoogleIdentity{}, fmt.Errorf("malformed Google ID token")
	}
	vCtx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()

	validator, err := getGoogleValidator()
	if err != nil {
		return GoogleIdentity{}, err
	}
	payload, err := validator.Validate(vCtx, credential, clientID)
	if err != nil {
		return GoogleIdentity{}, err
	}
	if payload.Issuer != "accounts.google.com" && payload.Issuer != "https://accounts.google.com" {
		return GoogleIdentity{}, fmt.Errorf("invalid Google token issuer")
	}
	verified, ok := payload.Claims["email_verified"].(bool)
	if !ok || !verified {
		return GoogleIdentity{}, fmt.Errorf("Google account email is not verified")
	}
	email, ok := payload.Claims["email"].(string)
	if !ok || !IsValidEmail(email) {
		return GoogleIdentity{}, fmt.Errorf("Google token missing valid email claim")
	}
	name := ""
	if rawName, ok := payload.Claims["name"].(string); ok {
		trimmed := strings.TrimSpace(rawName)
		if runes := []rune(trimmed); len(runes) > 120 {
			trimmed = string(runes[:120])
		}
		name = trimmed
	}
	return GoogleIdentity{Email: NormalizeEmail(email), Name: name}, nil
}

// AllowlistStore abstracts config/auth Firestore reads and mutations.
type AllowlistStore interface {
	LoadAuthConfig(ctx context.Context) (allowedEmails []string, revokedBefore map[string]float64, err error)
	SetRevokedBefore(ctx context.Context, emailHashKey string, revokedAt float64) error
	AddAllowedEmail(ctx context.Context, email string) error
	RemoveAllowedEmail(ctx context.Context, email, emailHashKey string, revokedAt float64) error
}

// FirestoreAllowlistStore implements AllowlistStore against config/auth.
type FirestoreAllowlistStore struct {
	Client  *firestore.Client
	Limiter schemas.Limiter
}

func (s *FirestoreAllowlistStore) LoadAuthConfig(ctx context.Context) ([]string, map[string]float64, error) {
	if err := schemas.WaitLimiter(ctx, s.Limiter); err != nil {
		return nil, nil, err
	}
	readCtx, cancel := context.WithTimeout(ctx, 10*time.Second)
	defer cancel()

	snap, err := s.Client.Collection("config").Doc("auth").Get(readCtx)
	if err != nil {
		if errors.Is(schemas.MapFirestoreErr(err), schemas.ErrDocumentNotFound) {
			return nil, map[string]float64{}, nil
		}
		return nil, nil, err
	}
	if !snap.Exists() {
		return nil, map[string]float64{}, nil
	}
	data := snap.Data()
	var emails []string
	if rawEmails, ok := data["allowed_emails"].([]any); ok {
		for _, item := range rawEmails {
			if str, ok := item.(string); ok {
				if norm := NormalizeEmail(str); norm != "" {
					emails = append(emails, norm)
				}
			}
		}
	}
	revoked := make(map[string]float64)
	if rawRev, ok := data["revoked_before"].(map[string]any); ok {
		for k, v := range rawRev {
			switch n := v.(type) {
			case float64:
				revoked[k] = n
			case int64:
				revoked[k] = float64(n)
			case int:
				revoked[k] = float64(n)
			}
		}
	}
	return emails, revoked, nil
}

func (s *FirestoreAllowlistStore) SetRevokedBefore(ctx context.Context, emailHashKey string, revokedAt float64) error {
	if err := schemas.WaitLimiter(ctx, s.Limiter); err != nil {
		return err
	}
	_, err := s.Client.Collection("config").Doc("auth").Set(
		ctx,
		map[string]any{"revoked_before": map[string]any{emailHashKey: revokedAt}},
		firestore.MergeAll,
	)
	return err
}

func (s *FirestoreAllowlistStore) AddAllowedEmail(ctx context.Context, email string) error {
	if err := schemas.WaitLimiter(ctx, s.Limiter); err != nil {
		return err
	}
	_, err := s.Client.Collection("config").Doc("auth").Set(
		ctx,
		map[string]any{"allowed_emails": firestore.ArrayUnion(email)},
		firestore.MergeAll,
	)
	return err
}

func (s *FirestoreAllowlistStore) RemoveAllowedEmail(ctx context.Context, email, emailHashKey string, revokedAt float64) error {
	if err := schemas.WaitLimiter(ctx, s.Limiter); err != nil {
		return err
	}
	_, err := s.Client.Collection("config").Doc("auth").Set(
		ctx,
		map[string]any{
			"allowed_emails": firestore.ArrayRemove(email),
			"revoked_before": map[string]any{emailHashKey: revokedAt},
		},
		firestore.MergeAll,
	)
	return err
}

// AllowlistManager caches allowlisted emails and per-user revocation timestamps with bounded stale fallback.
type AllowlistManager struct {
	Store           AllowlistStore
	BootstrapEmails map[string]struct{}
	CacheTTL        time.Duration

	mu                sync.RWMutex
	refreshMu         sync.Mutex
	generation        uint64
	cachedEmails      map[string]struct{}
	cachedRevocations map[string]float64
	lastLoaded        time.Time
}

// NewAllowlistManager initializes an AllowlistManager from bootstrap emails and TTL seconds.
func NewAllowlistManager(store AllowlistStore, bootstrap []string, cacheTTLSeconds int) *AllowlistManager {
	if cacheTTLSeconds < 1 {
		cacheTTLSeconds = 1
	}
	boot := make(map[string]struct{}, len(bootstrap))
	for _, e := range bootstrap {
		if norm := NormalizeEmail(e); norm != "" {
			boot[norm] = struct{}{}
		}
	}
	return &AllowlistManager{
		Store:             store,
		BootstrapEmails:   boot,
		CacheTTL:          time.Duration(cacheTTLSeconds) * time.Second,
		cachedRevocations: make(map[string]float64),
	}
}

// Invalidate forces the next read to reload from Firestore.
func (m *AllowlistManager) Invalidate() {
	m.mu.Lock()
	defer m.mu.Unlock()
	m.generation++
	m.cachedEmails = nil
	m.lastLoaded = time.Time{}
}

func (m *AllowlistManager) loadAuthConfig(ctx context.Context, forceRefresh bool) {
	if !forceRefresh {
		m.mu.RLock()
		fresh := m.cachedEmails != nil && time.Since(m.lastLoaded) < m.CacheTTL
		m.mu.RUnlock()
		if fresh {
			return
		}
	}

	m.refreshMu.Lock()
	defer m.refreshMu.Unlock()

	for attempt := 0; attempt < 2; attempt++ {
		m.mu.RLock()
		fresh := !forceRefresh && m.cachedEmails != nil && time.Since(m.lastLoaded) < m.CacheTTL
		startGen := m.generation
		m.mu.RUnlock()
		if fresh {
			return
		}

		merged := make(map[string]struct{}, len(m.BootstrapEmails))
		for e := range m.BootstrapEmails {
			merged[e] = struct{}{}
		}
		revoked := make(map[string]float64)

		if m.Store != nil {
			// Detach from the caller's cancellation so one disconnecting client cannot abort the shared refresh.
			refreshCtx, cancel := context.WithTimeout(context.WithoutCancel(ctx), 10*time.Second)
			emails, rev, err := m.Store.LoadAuthConfig(refreshCtx)
			cancel()
			if err != nil {
				slog.Error("Failed to read Firestore allowlist", "error", err)
				maxStale := max(m.CacheTTL*2, 30*time.Second)
				m.mu.Lock()
				if m.cachedEmails == nil || time.Since(m.lastLoaded) > maxStale {
					m.cachedEmails = merged
				}
				m.mu.Unlock()
				return
			}
			for _, e := range emails {
				if norm := NormalizeEmail(e); norm != "" {
					merged[norm] = struct{}{}
				}
			}
			for k, v := range rev {
				revoked[k] = v
			}
		}

		m.mu.Lock()
		if m.generation != startGen {
			// Invalidate() ran mid-flight; discard stale snapshot and retry once.
			m.mu.Unlock()
			continue
		}
		for k, v := range m.cachedRevocations {
			if v > revoked[k] {
				revoked[k] = v
			}
		}
		m.cachedEmails = merged
		m.cachedRevocations = revoked
		m.lastLoaded = time.Now()
		m.mu.Unlock()
		return
	}
}

// GetAllowedEmails returns a snapshot of the normalized allowlist set.
func (m *AllowlistManager) GetAllowedEmails(ctx context.Context, forceRefresh bool) map[string]struct{} {
	m.loadAuthConfig(ctx, forceRefresh)
	m.mu.RLock()
	defer m.mu.RUnlock()
	src := m.cachedEmails
	if src == nil {
		src = m.BootstrapEmails
	}
	out := make(map[string]struct{}, len(src))
	for e := range src {
		out[e] = struct{}{}
	}
	return out
}

// IsAllowed checks allowlist membership, performing one forced refresh if cache age >= 5s on miss.
func (m *AllowlistManager) IsAllowed(ctx context.Context, email string) bool {
	norm := NormalizeEmail(email)
	if norm == "" {
		return false
	}
	allowed := m.GetAllowedEmails(ctx, false)
	if _, ok := allowed[norm]; ok {
		return true
	}
	m.mu.RLock()
	stale := m.lastLoaded.IsZero() || time.Since(m.lastLoaded) >= 5*time.Second
	m.mu.RUnlock()
	if stale {
		allowed = m.GetAllowedEmails(ctx, true)
		_, ok := allowed[norm]
		return ok
	}
	return false
}

// IsTokenRevoked returns true if email has a revocation timestamp strictly newer than tokenIAT.
func (m *AllowlistManager) IsTokenRevoked(ctx context.Context, email string, tokenIAT float64) bool {
	norm := NormalizeEmail(email)
	if norm == "" {
		return true
	}
	m.loadAuthConfig(ctx, false)
	m.mu.RLock()
	cutoff := m.cachedRevocations[emailHash(norm)]
	m.mu.RUnlock()
	return cutoff > tokenIAT
}

// RevokeUserSessions records a server-side revocation cutoff for email (best-effort DB persistence).
func (m *AllowlistManager) RevokeUserSessions(ctx context.Context, email string) {
	norm := NormalizeEmail(email)
	if norm == "" {
		return
	}
	revokedAt := float64(time.Now().UnixNano()) / 1e9
	key := emailHash(norm)
	m.mu.Lock()
	m.cachedRevocations[key] = revokedAt
	m.mu.Unlock()
	if m.Store == nil {
		return
	}
	if err := m.Store.SetRevokedBefore(ctx, key, revokedAt); err != nil {
		slog.Warn("Failed to persist session revocation timestamp", "error", err)
	}
	m.Invalidate()
}

// AddAllowedEmail adds email to the Firestore allowlist and invalidates cache.
func (m *AllowlistManager) AddAllowedEmail(ctx context.Context, email string) error {
	norm := NormalizeEmail(email)
	if norm == "" || m.Store == nil {
		return nil
	}
	if err := m.Store.AddAllowedEmail(ctx, norm); err != nil {
		return err
	}
	m.Invalidate()
	return nil
}

// RemoveAllowedEmail removes email from the allowlist and immediately revokes active sessions.
func (m *AllowlistManager) RemoveAllowedEmail(ctx context.Context, email string) error {
	norm := NormalizeEmail(email)
	if norm == "" || m.Store == nil {
		return nil
	}
	revokedAt := float64(time.Now().UnixNano()) / 1e9
	key := emailHash(norm)
	if err := m.Store.RemoveAllowedEmail(ctx, norm, key, revokedAt); err != nil {
		return err
	}
	m.Invalidate()
	return nil
}
