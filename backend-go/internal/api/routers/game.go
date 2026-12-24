package routers

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"net/http"
	"regexp"
	"strconv"
	"strings"
	"time"

	"cloud.google.com/go/firestore"
	"github.com/walkernr/connections/backend-go/internal/api"
	"github.com/walkernr/connections/backend-go/internal/generator"
	"github.com/walkernr/connections/backend-go/internal/schemas"
	"github.com/walkernr/connections/backend-go/internal/settings"
	"google.golang.org/api/iterator"
)

var cursorControlRe = regexp.MustCompile(`[\x00-\x1f\x7f]+`)

// GameStore abstracts Firestore reads needed by /api/game/fetch and /api/game/browse.
type GameStore interface {
	LoadGame(ctx context.Context, gameID string) (*schemas.Game, error)
	LoadGameState(ctx context.Context, playerID, gameID string) (*schemas.GameState, error)
	ListGamesPage(ctx context.Context, cursor string, limit int) ([]map[string]any, error)
	GetGameStatesBatch(ctx context.Context, playerID string, gameIDs []string) (map[string]map[string]any, error)
}

// FirestoreGameStore implements GameStore against Cloud Firestore.
type FirestoreGameStore struct {
	Client  *firestore.Client
	Limiter schemas.Limiter
	Cfg     *settings.Settings
}

func (s *FirestoreGameStore) LoadGame(ctx context.Context, gameID string) (*schemas.Game, error) {
	return schemas.LoadGameFromDB(ctx, s.Client, s.Limiter, s.Cfg, gameID)
}

func (s *FirestoreGameStore) LoadGameState(ctx context.Context, playerID, gameID string) (*schemas.GameState, error) {
	return schemas.LoadGameStateFromDB(ctx, s.Client, s.Limiter, s.Cfg, playerID, gameID)
}

func (s *FirestoreGameStore) ListGamesPage(ctx context.Context, cursor string, limit int) ([]map[string]any, error) {
	if err := schemas.WaitLimiter(ctx, s.Limiter); err != nil {
		return nil, fmt.Errorf("%w: %v", schemas.ErrDatabase, err)
	}
	q := s.Client.Collection("games").OrderBy("timestamp", firestore.Desc)
	if cursor != "" {
		q = q.StartAfter(cursor)
	}
	q = q.Limit(limit)
	iter := q.Documents(ctx)
	defer iter.Stop()

	var results []map[string]any
	for {
		snap, err := iter.Next()
		if errors.Is(err, iterator.Done) {
			break
		}
		if err != nil {
			return nil, fmt.Errorf("%w: %v", schemas.ErrDatabase, err)
		}
		if data := snap.Data(); data != nil {
			results = append(results, data)
		}
	}
	return results, nil
}

func (s *FirestoreGameStore) GetGameStatesBatch(ctx context.Context, playerID string, gameIDs []string) (map[string]map[string]any, error) {
	out := make(map[string]map[string]any, len(gameIDs))
	if len(gameIDs) == 0 {
		return out, nil
	}
	if err := schemas.WaitLimiter(ctx, s.Limiter); err != nil {
		return nil, fmt.Errorf("%w: %v", schemas.ErrDatabase, err)
	}
	refs := make([]*firestore.DocumentRef, len(gameIDs))
	for i, gid := range gameIDs {
		refs[i] = s.Client.Collection("players").Doc(playerID).Collection("games").Doc(gid)
	}
	snaps, err := s.Client.GetAll(ctx, refs)
	if err != nil {
		return nil, fmt.Errorf("%w: %v", schemas.ErrDatabase, err)
	}
	for _, snap := range snaps {
		if snap == nil || !snap.Exists() {
			continue
		}
		data := snap.Data()
		if gid, ok := data["game_id"].(string); ok && gid != "" {
			out[gid] = data
		}
	}
	return out, nil
}

// GameDeps bundles dependencies for /api/game/* routes.
type GameDeps struct {
	Cfg              *settings.Settings
	Allowlist        *api.AllowlistManager
	Store            GameStore
	Generator        *generator.GameGenerator
	CreateLimiter    *api.SlidingWindowRateLimiter
	ConcurrencyGuard *api.ConcurrentUserGuard
}

func validateCursor(raw string) (string, error) {
	cleaned := strings.TrimFunc(raw, schemas.IsPythonSpace)
	if cleaned == "" {
		return "", nil
	}
	if len([]rune(cleaned)) > 64 || cursorControlRe.MatchString(cleaned) {
		return "", fmt.Errorf("Invalid pagination cursor.")
	}
	if _, err := schemas.ParseTimestamp(cleaned); err != nil {
		return "", fmt.Errorf("Invalid pagination cursor.")
	}
	return cleaned, nil
}

// RegisterGame mounts /api/game/* routes onto mux.
func RegisterGame(mux *http.ServeMux, d GameDeps) {
	mux.HandleFunc("POST /api/game/create", func(w http.ResponseWriter, r *http.Request) {
		if !api.VerifyCSRF(w, r, d.Cfg) {
			return
		}
		playerID, ok := api.CurrentPlayerID(w, r, d.Cfg, d.Allowlist)
		if !ok {
			return
		}
		var raw schemas.RawCreateGameRequest
		if !api.DecodeJSON(w, r, &raw) {
			return
		}
		payload, err := raw.Validate(d.Cfg)
		if err != nil {
			api.WriteError(w, http.StatusUnprocessableEntity, err.Error())
			return
		}
		if d.CreateLimiter != nil {
			allowed, retryAfter := d.CreateLimiter.Check(playerID)
			if !allowed {
				w.Header().Set("Retry-After", strconv.Itoa(retryAfter))
				api.WriteError(w, http.StatusTooManyRequests, "You have reached the hourly puzzle generation limit. Please try again later.")
				return
			}
		}
		if d.ConcurrencyGuard != nil {
			if !d.ConcurrencyGuard.TryAcquire(playerID) {
				api.WriteError(w, http.StatusTooManyRequests, "A puzzle is already being generated for your account. Please wait for it to finish.")
				return
			}
			defer d.ConcurrencyGuard.Release(playerID)
		}

		payload.PlayerID = playerID
		payload.MaxCreationRetries = min(payload.MaxCreationRetries, d.Cfg.MaxCreationRetries)

		rc := http.NewResponseController(w)
		headersSent := false
		emit := func(ev schemas.CreateGameEvent) error {
			data, mErr := json.Marshal(ev)
			if mErr != nil {
				return mErr
			}
			_ = rc.SetWriteDeadline(time.Now().Add(15 * time.Second))
			defer func() {
				_ = rc.SetWriteDeadline(time.Time{})
			}()
			if !headersSent {
				w.Header().Set("Content-Type", "text/event-stream")
				w.Header().Set("Cache-Control", "no-store")
				w.Header().Set("X-Accel-Buffering", "no")
				w.WriteHeader(http.StatusOK)
				headersSent = true
			}
			if _, wErr := fmt.Fprintf(w, "%s\n\n", data); wErr != nil {
				return wErr
			}
			if fErr := rc.Flush(); fErr != nil && !errors.Is(fErr, http.ErrNotSupported) {
				return fErr
			}
			return nil
		}

		if err := d.Generator.CreateGame(r.Context(), payload, emit); err != nil {
			if !headersSent && !errors.Is(err, context.Canceled) {
				api.WriteDomainError(w, r, err)
			}
		}
	})

	mux.HandleFunc("POST /api/game/fetch", func(w http.ResponseWriter, r *http.Request) {
		if !api.VerifyCSRF(w, r, d.Cfg) {
			return
		}
		playerID, ok := api.CurrentPlayerID(w, r, d.Cfg, d.Allowlist)
		if !ok {
			return
		}
		var payload schemas.GameID
		if !api.DecodeJSON(w, r, &payload) {
			return
		}
		gameID, err := schemas.ValidateGameID(payload.GameID)
		if err != nil {
			api.WriteError(w, http.StatusUnprocessableEntity, err.Error())
			return
		}
		gs, err := d.Store.LoadGameState(r.Context(), playerID, gameID)
		if err != nil {
			if errors.Is(err, schemas.ErrDocumentNotFound) {
				api.WriteError(w, http.StatusForbidden, "Puzzle solution is only available after completing the game.")
				return
			}
			api.WriteDomainError(w, r, err)
			return
		}
		if !(gs.Won || gs.Lost) {
			api.WriteError(w, http.StatusForbidden, "Puzzle solution is only available after completing the game.")
			return
		}
		game, err := d.Store.LoadGame(r.Context(), gameID)
		if err != nil {
			api.WriteDomainError(w, r, err)
			return
		}
		masked := *game
		masked.PlayerID = schemas.MaskCreatorID(game.PlayerID)
		if masked.TrueConnections == nil {
			masked.TrueConnections = []schemas.TrueConnection{}
		}
		api.WriteJSON(w, http.StatusOK, masked)
	})

	mux.HandleFunc("GET /api/game/browse", func(w http.ResponseWriter, r *http.Request) {
		playerID, ok := api.CurrentPlayerID(w, r, d.Cfg, d.Allowlist)
		if !ok {
			return
		}
		query := r.URL.Query()
		limit := 20
		if query.Has("limit") {
			parsed, err := strconv.Atoi(query.Get("limit"))
			if err != nil || parsed < 1 || parsed > 100 {
				api.WriteError(w, http.StatusUnprocessableEntity, "limit must be an integer between 1 and 100.")
				return
			}
			limit = parsed
		}
		rawCursor := query.Get("cursor")
		if len([]rune(rawCursor)) > 64 {
			api.WriteError(w, http.StatusUnprocessableEntity, "cursor must be 64 characters or fewer.")
			return
		}
		cursor, err := validateCursor(rawCursor)
		if err != nil {
			api.WriteError(w, http.StatusBadRequest, err.Error())
			return
		}

		fetched, err := d.Store.ListGamesPage(r.Context(), cursor, limit+1)
		if err != nil {
			api.WriteDomainError(w, r, err)
			return
		}
		hasMore := len(fetched) > limit
		pageGames := fetched
		if hasMore {
			pageGames = fetched[:limit]
		}
		var nextCursor *string
		if hasMore && len(pageGames) > 0 {
			if rawTS, ok := pageGames[len(pageGames)-1]["timestamp"]; ok && rawTS != nil {
				var s string
				switch t := rawTS.(type) {
				case string:
					s = t
				case time.Time:
					utc := t.UTC()
					if utc.Truncate(time.Microsecond).Nanosecond() == 0 {
						s = utc.Format("2006-01-02 15:04:05+00:00")
					} else {
						s = utc.Format("2006-01-02 15:04:05.000000+00:00")
					}
				}
				if s != "" {
					nextCursor = &s
				}
			}
		}

		pageIDs := make([]string, 0, len(pageGames))
		for _, gMap := range pageGames {
			if gid, ok := gMap["game_id"].(string); ok && gid != "" {
				pageIDs = append(pageIDs, gid)
			}
		}
		states, err := d.Store.GetGameStatesBatch(r.Context(), playerID, pageIDs)
		if err != nil {
			api.WriteDomainError(w, r, err)
			return
		}

		browsable := make([]schemas.BrowsableGame, 0, len(pageGames))
		for _, gMap := range pageGames {
			gid, _ := gMap["game_id"].(string)
			if gid == "" {
				continue
			}
			gameObj, gErr := schemas.GameFromMap(gMap, d.Cfg)
			if gErr != nil {
				slog.Error("Failed to validate browsed game", "game_id", schemas.SafeLogValue(gid), "error", gErr)
				continue
			}
			var gsObj *schemas.GameState
			if gsMap, exists := states[gid]; exists && gsMap != nil {
				parsedGS, gsErr := schemas.GameStateFromMap(gsMap, d.Cfg)
				if gsErr != nil {
					slog.Error("Failed to validate browsed game state", "game_id", schemas.SafeLogValue(gid), "error", gsErr)
					continue
				}
				gsObj = parsedGS
			}
			browsable = append(browsable, schemas.BrowsableGameFromState(gameObj, gsObj))
		}

		api.WriteJSON(w, http.StatusOK, schemas.BrowsableGames{
			Games:      browsable,
			NextCursor: nextCursor,
			HasMore:    hasMore,
		})
	})
}
