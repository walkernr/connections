package routers

import (
	"context"
	"log/slog"
	"net/http"
	"strings"
	"time"

	"github.com/walkernr/connections/backend-go/internal/api"
	"github.com/walkernr/connections/backend-go/internal/schemas"
	"github.com/walkernr/connections/backend-go/internal/settings"
)

// AuthDeps bundles dependencies for /api/auth/* routes.
type AuthDeps struct {
	Cfg            *settings.Settings
	Allowlist      *api.AllowlistManager
	AccessRequests *api.AccessRequestManager
	RateLimiter    *api.SlidingWindowRateLimiter
	VerifyGoogle   api.GoogleTokenVerifier
	SendWebhook    func(ctx context.Context, webhookURL, webhookToken, email, name, note, appURL string) bool
}

type googleLoginRequest struct {
	Credential string `json:"credential"`
}

type accessRequestPayload struct {
	RequestToken string                   `json:"request_token"`
	Note         schemas.Optional[string] `json:"note"`
}

type accessRequestResponse struct {
	Status           string `json:"status"`
	Email            string `json:"email"`
	AlreadyRequested bool   `json:"already_requested"`
}

type authConfigResponse struct {
	AuthRequired   bool   `json:"auth_required"`
	GoogleClientID string `json:"google_client_id"`
}

type authMeResponse struct {
	Email                 string `json:"email"`
	AuthRequired          bool   `json:"auth_required"`
	IsAdmin               bool   `json:"is_admin"`
	PendingAccessRequests int    `json:"pending_access_requests"`
}

func primaryAppURL(allowedHosts []string) string {
	for _, host := range allowedHosts {
		if strings.HasPrefix(strings.ToLower(host), "https://") {
			return strings.TrimRight(host, "/")
		}
	}
	return ""
}

// RegisterAuth mounts /api/auth/* routes onto mux.
func RegisterAuth(mux *http.ServeMux, d AuthDeps) {
	verifier := d.VerifyGoogle
	if verifier == nil {
		verifier = api.VerifyGoogleIDToken
	}
	sendWebhook := d.SendWebhook
	if sendWebhook == nil {
		sendWebhook = func(ctx context.Context, webhookURL, webhookToken, email, name, note, appURL string) bool {
			return api.SendAccessRequestNotification(ctx, webhookURL, webhookToken, email, name, note, appURL, nil, nil)
		}
	}

	mux.HandleFunc("GET /api/auth/config", func(w http.ResponseWriter, r *http.Request) {
		api.WriteJSON(w, http.StatusOK, authConfigResponse{
			AuthRequired:   api.IsAuthRequired(d.Cfg),
			GoogleClientID: d.Cfg.GoogleOAuthClientID,
		})
	})

	mux.HandleFunc("GET /api/auth/me", func(w http.ResponseWriter, r *http.Request) {
		playerID, ok := api.CurrentPlayerID(w, r, d.Cfg, d.Allowlist)
		if !ok {
			return
		}
		authReq := api.IsAuthRequired(d.Cfg)
		csrfName := api.GetCSRFCookieName(d.Cfg)
		if authReq {
			c, err := r.Cookie(csrfName)
			if err != nil || c.Value == "" {
				tok, genErr := api.GenerateCSRFToken()
				if genErr != nil {
					api.WriteError(w, http.StatusInternalServerError, "Internal server error.")
					return
				}
				http.SetCookie(w, &http.Cookie{
					Name:     csrfName,
					Value:    tok,
					Path:     "/",
					MaxAge:   d.Cfg.SessionTTLDays * 86400,
					HttpOnly: false,
					Secure:   api.IsSecureCookieEnv(d.Cfg),
					SameSite: http.SameSiteLaxMode,
				})
			}
		}
		admin := api.IsAdminEmail(playerID, d.Cfg)
		pending := 0
		if admin {
			pending = d.AccessRequests.CountPendingRequests(r.Context())
		}
		api.WriteJSON(w, http.StatusOK, authMeResponse{
			Email:                 playerID,
			AuthRequired:          authReq,
			IsAdmin:               admin,
			PendingAccessRequests: pending,
		})
	})

	mux.HandleFunc("POST /api/auth/google", func(w http.ResponseWriter, r *http.Request) {
		if !api.EnforceAuthRateLimit(w, r, d.Cfg, d.RateLimiter) {
			return
		}
		var payload googleLoginRequest
		if !api.DecodeJSON(w, r, &payload) {
			return
		}
		if credLen := len([]rune(payload.Credential)); credLen == 0 || credLen > 8192 {
			api.WriteError(w, http.StatusUnprocessableEntity, "credential must be between 1 and 8192 characters.")
			return
		}
		secret := d.Cfg.SessionSecret.Value()
		if d.Cfg.GoogleOAuthClientID == "" || secret == "" {
			slog.Error("Google OAuth login attempted without OAuth/session configuration")
			api.WriteError(w, http.StatusServiceUnavailable, "Authentication is not configured on this server.")
			return
		}
		identity, err := verifier(r.Context(), payload.Credential, d.Cfg.GoogleOAuthClientID)
		if err != nil {
			slog.Warn("Invalid Google ID token rejected", "error", err)
			api.WriteError(w, http.StatusUnauthorized, "Invalid Google credentials.")
			return
		}
		email := identity.Email
		if !d.Allowlist.IsAllowed(r.Context(), email) {
			slog.Warn("Unauthorized sign-in attempt blocked", "email", email)
			existing, getErr := d.AccessRequests.GetRequest(r.Context(), email)
			if getErr != nil {
				slog.Warn("Failed to fetch existing access request", "error", getErr)
			}
			var reqStatus any
			if existing != nil {
				if st, ok := existing["status"]; ok {
					reqStatus = st
				}
			}
			reqToken, tokErr := api.CreateAccessRequestToken(email, identity.Name, secret, 600)
			if tokErr != nil {
				api.WriteError(w, http.StatusInternalServerError, "Internal server error.")
				return
			}
			api.WriteJSON(w, http.StatusForbidden, map[string]any{
				"detail":         "Your account is not on the Connections access list.",
				"code":           "not_allowlisted",
				"email":          email,
				"name":           identity.Name,
				"request_status": reqStatus,
				"request_token":  reqToken,
			})
			return
		}

		ttlSeconds := d.Cfg.SessionTTLDays * 86400
		sessionToken, err := api.CreateSessionToken(email, secret, ttlSeconds)
		if err != nil {
			api.WriteError(w, http.StatusInternalServerError, "Internal server error.")
			return
		}
		csrfToken, err := api.GenerateCSRFToken()
		if err != nil {
			api.WriteError(w, http.StatusInternalServerError, "Internal server error.")
			return
		}
		secureCookie := api.IsSecureCookieEnv(d.Cfg)
		http.SetCookie(w, &http.Cookie{
			Name:     api.GetSessionCookieName(d.Cfg),
			Value:    sessionToken,
			Path:     "/",
			MaxAge:   ttlSeconds,
			HttpOnly: true,
			Secure:   secureCookie,
			SameSite: http.SameSiteLaxMode,
		})
		http.SetCookie(w, &http.Cookie{
			Name:     api.GetCSRFCookieName(d.Cfg),
			Value:    csrfToken,
			Path:     "/",
			MaxAge:   ttlSeconds,
			HttpOnly: false,
			Secure:   secureCookie,
			SameSite: http.SameSiteLaxMode,
		})
		admin := api.IsAdminEmail(email, d.Cfg)
		pending := 0
		if admin {
			pending = d.AccessRequests.CountPendingRequests(r.Context())
		}
		slog.Info("User authenticated successfully", "email", email)
		api.WriteJSON(w, http.StatusOK, authMeResponse{
			Email:                 email,
			AuthRequired:          api.IsAuthRequired(d.Cfg),
			IsAdmin:               admin,
			PendingAccessRequests: pending,
		})
	})

	mux.HandleFunc("POST /api/auth/request-access", func(w http.ResponseWriter, r *http.Request) {
		if !api.EnforceAuthRateLimit(w, r, d.Cfg, d.RateLimiter) {
			return
		}
		var payload accessRequestPayload
		if !api.DecodeJSON(w, r, &payload) {
			return
		}
		if tokLen := len([]rune(payload.RequestToken)); tokLen == 0 || tokLen > 2048 {
			api.WriteError(w, http.StatusUnprocessableEntity, "request_token must be between 1 and 2048 characters.")
			return
		}
		if payload.Note.Set && payload.Note.Null {
			api.WriteError(w, http.StatusUnprocessableEntity, "note must be a string.")
			return
		}
		rawNote := payload.Note.Value
		if len([]rune(rawNote)) > 300 {
			api.WriteError(w, http.StatusUnprocessableEntity, "note must be 300 characters or fewer.")
			return
		}
		secret := d.Cfg.SessionSecret.Value()
		if secret == "" {
			api.WriteError(w, http.StatusServiceUnavailable, "Access requests are not configured on this server.")
			return
		}
		identity := api.VerifyAccessRequestToken(payload.RequestToken, secret)
		if identity == nil {
			api.WriteError(w, http.StatusUnauthorized, "Your verification expired. Please sign in with Google again.")
			return
		}
		if d.Allowlist.IsAllowed(r.Context(), identity.Email) {
			api.WriteJSON(w, http.StatusOK, accessRequestResponse{
				Status:           "already_approved",
				Email:            identity.Email,
				AlreadyRequested: true,
			})
			return
		}
		cleanedNote := api.SanitizeNote(rawNote, 300)
		record, createdNew, err := d.AccessRequests.CreateOrGetRequest(r.Context(), identity.Email, identity.Name, cleanedNote)
		if err != nil {
			api.WriteDomainError(w, r, err)
			return
		}
		if createdNew && d.Cfg.AccessRequestWebhookURL != "" {
			appURL := primaryAppURL(d.Cfg.AllowedHosts)
			sendWebhook(
				r.Context(),
				d.Cfg.AccessRequestWebhookURL,
				d.Cfg.AccessRequestWebhookToken.Value(),
				identity.Email,
				identity.Name,
				cleanedNote,
				appURL,
			)
		}
		st, _ := record["status"].(string)
		if st == "" {
			st = "pending"
		}
		action := "re-checked"
		if createdNew {
			action = "created"
		}
		slog.Info("Access request processed", "action", action, "email", identity.Email, "status", st)
		api.WriteJSON(w, http.StatusOK, accessRequestResponse{
			Status:           st,
			Email:            identity.Email,
			AlreadyRequested: !createdNew,
		})
	})

	mux.HandleFunc("POST /api/auth/logout", func(w http.ResponseWriter, r *http.Request) {
		if !api.VerifyCSRF(w, r, d.Cfg) {
			return
		}
		secureCookie := api.IsSecureCookieEnv(d.Cfg)
		sessionName := api.GetSessionCookieName(d.Cfg)
		secret := d.Cfg.SessionSecret.Value()
		if cookie, err := r.Cookie(sessionName); err == nil && cookie.Value != "" && secret != "" {
			if claims := api.VerifySessionClaims(cookie.Value, secret); claims != nil {
				d.Allowlist.RevokeUserSessions(r.Context(), claims.Email)
			}
		}
		expired := time.Unix(0, 0).UTC()
		http.SetCookie(w, &http.Cookie{
			Name:     sessionName,
			Value:    "",
			Path:     "/",
			MaxAge:   -1,
			Expires:  expired,
			HttpOnly: true,
			Secure:   secureCookie,
			SameSite: http.SameSiteLaxMode,
		})
		http.SetCookie(w, &http.Cookie{
			Name:     api.GetCSRFCookieName(d.Cfg),
			Value:    "",
			Path:     "/",
			MaxAge:   -1,
			Expires:  expired,
			HttpOnly: false,
			Secure:   secureCookie,
			SameSite: http.SameSiteLaxMode,
		})
		api.WriteJSON(w, http.StatusOK, map[string]string{"status": "signed_out"})
	})
}
