package routers

import (
	"net/http"

	"github.com/walkernr/connections/backend-go/internal/api"
	"github.com/walkernr/connections/backend-go/internal/schemas"
	"github.com/walkernr/connections/backend-go/internal/session"
	"github.com/walkernr/connections/backend-go/internal/settings"
)

// SessionDeps bundles dependencies for /api/session/* routes.
type SessionDeps struct {
	Cfg       *settings.Settings
	Allowlist *api.AllowlistManager
	Session   *session.Session
}

// RegisterSession mounts /api/session/* routes onto mux.
func RegisterSession(mux *http.ServeMux, d SessionDeps) {
	mux.HandleFunc("POST /api/session/get", func(w http.ResponseWriter, r *http.Request) {
		if !api.VerifyCSRF(w, r, d.Cfg) {
			return
		}
		playerID, ok := api.CurrentPlayerID(w, r, d.Cfg, d.Allowlist)
		if !ok {
			return
		}
		var payload schemas.GameStateID
		if !api.DecodeJSON(w, r, &payload) {
			return
		}
		if _, err := schemas.ValidatePlayerID(payload.PlayerID); err != nil {
			api.WriteError(w, http.StatusUnprocessableEntity, err.Error())
			return
		}
		gameID, err := schemas.ValidateGameID(payload.GameID)
		if err != nil {
			api.WriteError(w, http.StatusUnprocessableEntity, err.Error())
			return
		}
		gs, err := d.Session.LoadOrStartGame(r.Context(), schemas.GameStateID{
			GameID:   gameID,
			PlayerID: playerID,
		})
		if err != nil {
			api.WriteDomainError(w, r, err)
			return
		}
		gs.EnsureSlices()
		api.WriteJSON(w, http.StatusOK, gs)
	})

	mux.HandleFunc("POST /api/session/submit", func(w http.ResponseWriter, r *http.Request) {
		if !api.VerifyCSRF(w, r, d.Cfg) {
			return
		}
		playerID, ok := api.CurrentPlayerID(w, r, d.Cfg, d.Allowlist)
		if !ok {
			return
		}
		var payload schemas.ConnectionTurnSubmission
		if !api.DecodeJSON(w, r, &payload) {
			return
		}
		if _, err := schemas.ValidatePlayerID(payload.PlayerID); err != nil {
			api.WriteError(w, http.StatusUnprocessableEntity, err.Error())
			return
		}
		payload.PlayerID = playerID
		if err := payload.Validate(); err != nil {
			api.WriteError(w, http.StatusUnprocessableEntity, err.Error())
			return
		}
		gs, err := d.Session.SubmitTurn(r.Context(), payload)
		if err != nil {
			api.WriteDomainError(w, r, err)
			return
		}
		gs.EnsureSlices()
		api.WriteJSON(w, http.StatusOK, gs)
	})
}
