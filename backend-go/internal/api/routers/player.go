package routers

import (
	"context"
	"errors"
	"net/http"

	"cloud.google.com/go/firestore"
	"github.com/walkernr/connections/backend-go/internal/api"
	"github.com/walkernr/connections/backend-go/internal/schemas"
	"github.com/walkernr/connections/backend-go/internal/settings"
)

// PlayerStore abstracts player lookup and atomic creation.
type PlayerStore interface {
	LoadPlayer(ctx context.Context, playerID string) (*schemas.Player, error)
	CreatePlayer(ctx context.Context, player *schemas.Player) error
}

// FirestorePlayerStore implements PlayerStore against Cloud Firestore.
type FirestorePlayerStore struct {
	Client  *firestore.Client
	Limiter schemas.Limiter
}

func (s *FirestorePlayerStore) LoadPlayer(ctx context.Context, playerID string) (*schemas.Player, error) {
	return schemas.LoadPlayerFromDB(ctx, s.Client, s.Limiter, playerID)
}

func (s *FirestorePlayerStore) CreatePlayer(ctx context.Context, player *schemas.Player) error {
	return schemas.CreatePlayerInDB(ctx, s.Client, s.Limiter, player)
}

// PlayerDeps bundles dependencies for /api/player/* routes.
type PlayerDeps struct {
	Cfg       *settings.Settings
	Allowlist *api.AllowlistManager
	Store     PlayerStore
}

// RegisterPlayer mounts /api/player/* routes onto mux.
func RegisterPlayer(mux *http.ServeMux, d PlayerDeps) {
	mux.HandleFunc("GET /api/player/current", func(w http.ResponseWriter, r *http.Request) {
		playerID, ok := api.CurrentPlayerID(w, r, d.Cfg, d.Allowlist)
		if !ok {
			return
		}
		player, err := d.Store.LoadPlayer(r.Context(), playerID)
		if err == nil {
			api.WriteJSON(w, http.StatusOK, player)
			return
		}
		if !errors.Is(err, schemas.ErrDocumentNotFound) {
			api.WriteDomainError(w, r, err)
			return
		}
		created, err := schemas.NewPlayer(playerID)
		if err != nil {
			api.WriteError(w, http.StatusUnprocessableEntity, err.Error())
			return
		}
		if err := d.Store.CreatePlayer(r.Context(), created); err != nil {
			if errors.Is(err, schemas.ErrAlreadyExists) {
				existing, loadErr := d.Store.LoadPlayer(r.Context(), playerID)
				if loadErr != nil {
					api.WriteDomainError(w, r, loadErr)
					return
				}
				api.WriteJSON(w, http.StatusOK, existing)
				return
			}
			api.WriteDomainError(w, r, err)
			return
		}
		api.WriteJSON(w, http.StatusOK, created)
	})
}
