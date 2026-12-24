package api

import (
	"crypto/hmac"
	"log/slog"
	"net/http"
	"strconv"
	"strings"

	"github.com/walkernr/connections/backend-go/internal/settings"
)

// EnforceAuthRateLimit checks per-IP sliding window limits on unauthenticated auth endpoints.
func EnforceAuthRateLimit(w http.ResponseWriter, r *http.Request, cfg *settings.Settings, limiter *SlidingWindowRateLimiter) bool {
	if limiter == nil {
		return true
	}
	ip := ExtractClientIP(r, cfg.ForwardedAllowIPs)
	allowed, retryAfter := limiter.Check(ip)
	if !allowed {
		w.Header().Set("Retry-After", strconv.Itoa(retryAfter))
		WriteError(w, http.StatusTooManyRequests, "Too many authentication attempts. Please wait a moment and try again.")
		return false
	}
	return true
}

// VerifyCSRF checks double-submit CSRF cookie and X-CSRF-Token header on state-changing methods.
func VerifyCSRF(w http.ResponseWriter, r *http.Request, cfg *settings.Settings) bool {
	if !IsAuthRequired(cfg) {
		return true
	}
	switch strings.ToUpper(r.Method) {
	case http.MethodPost, http.MethodPut, http.MethodPatch, http.MethodDelete:
	default:
		return true
	}
	cookieName := GetCSRFCookieName(cfg)
	cookie, err := r.Cookie(cookieName)
	cookieToken := ""
	if err == nil {
		cookieToken = cookie.Value
	}
	headerToken := r.Header.Get(CSRFHeaderName)
	if cookieToken == "" || headerToken == "" || !isASCII(cookieToken) || !isASCII(headerToken) ||
		!hmac.Equal([]byte(cookieToken), []byte(headerToken)) {
		WriteError(w, http.StatusForbidden, "CSRF validation failed")
		return false
	}
	return true
}

// CurrentPlayerID resolves the authenticated player's email (or "local-player" when auth is disabled).
func CurrentPlayerID(w http.ResponseWriter, r *http.Request, cfg *settings.Settings, allowlist *AllowlistManager) (string, bool) {
	cookieName := GetSessionCookieName(cfg)
	sessionToken := ""
	if cookie, err := r.Cookie(cookieName); err == nil {
		sessionToken = cookie.Value
	}
	secret := cfg.SessionSecret.Value()

	if !IsAuthRequired(cfg) {
		if sessionToken != "" && secret != "" {
			if claims := VerifySessionClaims(sessionToken, secret); claims != nil {
				return claims.Email, true
			}
		}
		return "local-player", true
	}

	if sessionToken == "" || secret == "" {
		WriteError(w, http.StatusUnauthorized, "Authentication required")
		return "", false
	}
	claims := VerifySessionClaims(sessionToken, secret)
	if claims == nil {
		WriteError(w, http.StatusUnauthorized, "Session expired or invalid")
		return "", false
	}
	if allowlist == nil {
		slog.Error("Allowlist manager is nil while authentication is required")
		WriteError(w, http.StatusInternalServerError, "Internal server error.")
		return "", false
	}
	if allowlist.IsTokenRevoked(r.Context(), claims.Email, claims.IAT) {
		WriteError(w, http.StatusUnauthorized, "Session expired or invalid")
		return "", false
	}
	if !allowlist.IsAllowed(r.Context(), claims.Email) {
		WriteError(w, http.StatusForbidden, "Account is not authorized")
		return "", false
	}
	return claims.Email, true
}

// RequireAdmin verifies the caller is authenticated and authorized as an administrator.
func RequireAdmin(w http.ResponseWriter, r *http.Request, cfg *settings.Settings, allowlist *AllowlistManager) (string, bool) {
	playerID, ok := CurrentPlayerID(w, r, cfg, allowlist)
	if !ok {
		return "", false
	}
	if !IsAdminEmail(playerID, cfg) {
		WriteError(w, http.StatusForbidden, "Admin privileges required")
		return "", false
	}
	return playerID, true
}
