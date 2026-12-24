package routers

import (
	"fmt"
	"log/slog"
	"net/http"
	"sort"

	"github.com/walkernr/connections/backend-go/internal/api"
	"github.com/walkernr/connections/backend-go/internal/settings"
)

// AdminDeps bundles dependencies for /api/admin/* routes.
type AdminDeps struct {
	Cfg            *settings.Settings
	Allowlist      *api.AllowlistManager
	AccessRequests *api.AccessRequestManager
}

type accessRequestItem struct {
	Email       string `json:"email"`
	Name        string `json:"name"`
	Note        string `json:"note"`
	Status      string `json:"status"`
	RequestedAt string `json:"requested_at"`
}

type adminAccessOverview struct {
	PendingRequests []accessRequestItem `json:"pending_requests"`
	AllowedEmails   []string            `json:"allowed_emails"`
	AdminEmails     []string            `json:"admin_emails"`
	BootstrapEmails []string            `json:"bootstrap_emails"`
	AuthRequired    bool                `json:"auth_required"`
}

type adminEmailAction struct {
	Email string `json:"email"`
}

type adminActionResponse struct {
	Status string `json:"status"`
	Email  string `json:"email"`
}

func sortedKeys(set map[string]struct{}) []string {
	out := make([]string, 0, len(set))
	for k := range set {
		out = append(out, k)
	}
	sort.Strings(out)
	return out
}

func strOrDefault(m map[string]any, key, def string) string {
	v, ok := m[key]
	if !ok || v == nil {
		return def
	}
	if s, ok := v.(string); ok {
		return s
	}
	return fmt.Sprintf("%v", v)
}

// RegisterAdmin mounts /api/admin/* routes onto mux.
func RegisterAdmin(mux *http.ServeMux, d AdminDeps) {
	mux.HandleFunc("GET /api/admin/access", func(w http.ResponseWriter, r *http.Request) {
		if _, ok := api.RequireAdmin(w, r, d.Cfg, d.Allowlist); !ok {
			return
		}
		allowed := sortedKeys(d.Allowlist.GetAllowedEmails(r.Context(), true))
		pendingRaw, err := d.AccessRequests.ListPendingRequests(r.Context(), 100)
		if err != nil {
			api.WriteDomainError(w, r, err)
			return
		}
		pending := make([]accessRequestItem, 0, len(pendingRaw))
		for _, item := range pendingRaw {
			email := strOrDefault(item, "email", "")
			if email == "" {
				continue
			}
			pending = append(pending, accessRequestItem{
				Email:       email,
				Name:        strOrDefault(item, "name", ""),
				Note:        strOrDefault(item, "note", ""),
				Status:      strOrDefault(item, "status", "pending"),
				RequestedAt: strOrDefault(item, "requested_at", ""),
			})
		}
		api.WriteJSON(w, http.StatusOK, adminAccessOverview{
			PendingRequests: pending,
			AllowedEmails:   allowed,
			AdminEmails:     sortedKeys(api.GetNormalizedAdminEmails(d.Cfg)),
			BootstrapEmails: sortedKeys(d.Allowlist.BootstrapEmails),
			AuthRequired:    api.IsAuthRequired(d.Cfg),
		})
	})

	decodeEmailAction := func(w http.ResponseWriter, r *http.Request) (string, bool) {
		var payload adminEmailAction
		if !api.DecodeJSON(w, r, &payload) {
			return "", false
		}
		if emailLen := len([]rune(payload.Email)); emailLen < 3 || emailLen > 254 {
			api.WriteError(w, http.StatusUnprocessableEntity, "email must be between 3 and 254 characters.")
			return "", false
		}
		email := api.NormalizeEmail(payload.Email)
		if !api.IsValidEmail(email) {
			api.WriteError(w, http.StatusBadRequest, "Please enter a valid email address.")
			return "", false
		}
		return email, true
	}

	mux.HandleFunc("POST /api/admin/access/approve", func(w http.ResponseWriter, r *http.Request) {
		if !api.VerifyCSRF(w, r, d.Cfg) {
			return
		}
		adminEmail, ok := api.RequireAdmin(w, r, d.Cfg, d.Allowlist)
		if !ok {
			return
		}
		email, ok := decodeEmailAction(w, r)
		if !ok {
			return
		}
		if err := d.Allowlist.AddAllowedEmail(r.Context(), email); err != nil {
			api.WriteDomainError(w, r, err)
			return
		}
		if _, err := d.AccessRequests.UpdateStatus(r.Context(), email, "approved", adminEmail); err != nil {
			api.WriteDomainError(w, r, err)
			return
		}
		slog.Info("Admin approved access", "admin", adminEmail, "email", email)
		api.WriteJSON(w, http.StatusOK, adminActionResponse{Status: "approved", Email: email})
	})

	mux.HandleFunc("POST /api/admin/access/deny", func(w http.ResponseWriter, r *http.Request) {
		if !api.VerifyCSRF(w, r, d.Cfg) {
			return
		}
		adminEmail, ok := api.RequireAdmin(w, r, d.Cfg, d.Allowlist)
		if !ok {
			return
		}
		email, ok := decodeEmailAction(w, r)
		if !ok {
			return
		}
		if _, err := d.AccessRequests.UpdateStatus(r.Context(), email, "denied", adminEmail); err != nil {
			api.WriteDomainError(w, r, err)
			return
		}
		slog.Info("Admin denied access request", "admin", adminEmail, "email", email)
		api.WriteJSON(w, http.StatusOK, adminActionResponse{Status: "denied", Email: email})
	})

	mux.HandleFunc("POST /api/admin/access/remove", func(w http.ResponseWriter, r *http.Request) {
		if !api.VerifyCSRF(w, r, d.Cfg) {
			return
		}
		adminEmail, ok := api.RequireAdmin(w, r, d.Cfg, d.Allowlist)
		if !ok {
			return
		}
		email, ok := decodeEmailAction(w, r)
		if !ok {
			return
		}
		admins := api.GetNormalizedAdminEmails(d.Cfg)
		_, isAdmin := admins[email]
		_, isBootstrap := d.Allowlist.BootstrapEmails[email]
		if isAdmin || isBootstrap || email == api.NormalizeEmail(adminEmail) {
			api.WriteError(w, http.StatusBadRequest, "Admin and bootstrap owner accounts cannot be removed from the app.")
			return
		}
		if err := d.Allowlist.RemoveAllowedEmail(r.Context(), email); err != nil {
			api.WriteDomainError(w, r, err)
			return
		}
		slog.Info("Admin removed access", "admin", adminEmail, "email", email)
		api.WriteJSON(w, http.StatusOK, adminActionResponse{Status: "removed", Email: email})
	})
}
