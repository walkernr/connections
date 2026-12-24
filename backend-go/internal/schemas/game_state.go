package schemas

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"

	"cloud.google.com/go/firestore"
	"github.com/walkernr/connections/backend-go/internal/settings"
)

// GameState represents a single player's in-progress or completed game session.
type GameState struct {
	GameGeneration
	TrueConnections  []TrueConnection  `json:"true_connections"`
	FalseConnections []FalseConnection `json:"false_connections"`
	Won              bool              `json:"won"`
	Lost             bool              `json:"lost"`
	Mistakes         int               `json:"mistakes"`
	RemainingEntries []string          `json:"remaining_entries"`
	TurnCount        int               `json:"turn_count"`
	GuessHistory     [][]string        `json:"guess_history"`
}

// EnsureSlices initializes nil slices to empty slices so JSON marshals [] rather than null.
func (gs *GameState) EnsureSlices() {
	if gs.TrueConnections == nil {
		gs.TrueConnections = []TrueConnection{}
	}
	if gs.FalseConnections == nil {
		gs.FalseConnections = []FalseConnection{}
	}
	if gs.RemainingEntries == nil {
		gs.RemainingEntries = []string{}
	}
	if gs.GuessHistory == nil {
		gs.GuessHistory = [][]string{}
	}
}

// GameStateFromMap validates and parses a GameState from Firestore or JSON data.
func GameStateFromMap(m map[string]any, cfg *settings.Settings) (*GameState, error) {
	gen, err := gameGenerationFromMap(m, cfg)
	if err != nil {
		return nil, err
	}
	trueConns, err := parseTrueConnectionsField(m["true_connections"])
	if err != nil {
		return nil, err
	}
	falseConns := []FalseConnection{}
	if rawFalse, exists := m["false_connections"]; exists && rawFalse != nil {
		rawList, ok := rawFalse.([]any)
		if !ok {
			return nil, fmt.Errorf("false_connections must be a list")
		}
		falseConns = make([]FalseConnection, 0, len(rawList))
		for _, item := range rawList {
			fm, ok := item.(map[string]any)
			if !ok {
				return nil, fmt.Errorf("false_connections element must be an object")
			}
			fc, err := FalseConnectionFromMap(fm)
			if err != nil {
				return nil, err
			}
			falseConns = append(falseConns, fc)
		}
	}
	won, err := toBoolDefault(m, "won", false)
	if err != nil {
		return nil, err
	}
	lost, err := toBoolDefault(m, "lost", false)
	if err != nil {
		return nil, err
	}
	if won && lost {
		return nil, fmt.Errorf("GameState cannot be both won and lost simultaneously")
	}
	mistakes, err := toNonNegIntDefault(m, "mistakes", 0)
	if err != nil {
		return nil, err
	}
	turnCount, err := toNonNegIntDefault(m, "turn_count", 0)
	if err != nil {
		return nil, err
	}
	remaining, err := toStringSlice(m["remaining_entries"], false)
	if err != nil {
		return nil, fmt.Errorf("remaining_entries: %w", err)
	}
	history := [][]string{}
	if rawHist, exists := m["guess_history"]; exists {
		var err error
		history, err = parseGuessHistory(rawHist)
		if err != nil {
			return nil, err
		}
	}
	gs := &GameState{
		GameGeneration:   gen,
		TrueConnections:  trueConns,
		FalseConnections: falseConns,
		Won:              won,
		Lost:             lost,
		Mistakes:         mistakes,
		RemainingEntries: remaining,
		TurnCount:        turnCount,
		GuessHistory:     history,
	}
	gs.EnsureSlices()
	return gs, nil
}

func parseGuessHistory(v any) ([][]string, error) {
	if v == nil {
		return nil, fmt.Errorf("guess_history must be a list, not null")
	}
	rawList, ok := v.([]any)
	if !ok {
		if typed, ok := v.([][]string); ok {
			out := make([][]string, len(typed))
			for i, row := range typed {
				out[i] = CloneStrings(row)
			}
			return out, nil
		}
		return nil, fmt.Errorf("guess_history must be a list")
	}
	out := make([][]string, 0, len(rawList))
	for _, item := range rawList {
		row, err := toStringSlice(item, false)
		if err != nil {
			return nil, fmt.Errorf("guess_history row: %w", err)
		}
		out = append(out, row)
	}
	return out, nil
}

// ToMap converts GameState to a Firestore-compatible map.
func (gs *GameState) ToMap() map[string]any {
	gs.EnsureSlices()
	m := gs.GameGeneration.toBaseMap()
	trueConns := make([]any, 0, len(gs.TrueConnections))
	for _, c := range gs.TrueConnections {
		trueConns = append(trueConns, c.ToMap())
	}
	falseConns := make([]any, 0, len(gs.FalseConnections))
	for _, c := range gs.FalseConnections {
		falseConns = append(falseConns, c.ToMap())
	}
	// Note: encoded as []any of []any to match Python's model_dump(mode="json") if supported.
	history := make([]any, 0, len(gs.GuessHistory))
	for _, row := range gs.GuessHistory {
		rowCopy := make([]any, len(row))
		for i, s := range row {
			rowCopy[i] = s
		}
		history = append(history, rowCopy)
	}
	m["true_connections"] = trueConns
	m["false_connections"] = falseConns
	m["won"] = gs.Won
	m["lost"] = gs.Lost
	m["mistakes"] = gs.Mistakes
	// CloneStrings guarantees an empty non-nil slice so Firestore writes [] instead of NULL on win.
	m["remaining_entries"] = CloneStrings(gs.RemainingEntries)
	m["turn_count"] = gs.TurnCount
	m["guess_history"] = history
	return m
}

// ConnectionTurnSubmission is the client payload for POST /api/session/submit.
type ConnectionTurnSubmission struct {
	GameID   string   `json:"game_id"`
	PlayerID string   `json:"player_id"`
	Entries  []string `json:"entries"`
}

// UnmarshalJSON rejects explicit null entries (e.g. ["A", null]) instead of coercing them to "".
func (s *ConnectionTurnSubmission) UnmarshalJSON(data []byte) error {
	var raw struct {
		GameID   string    `json:"game_id"`
		PlayerID string    `json:"player_id"`
		Entries  []*string `json:"entries"`
	}
	if err := json.Unmarshal(data, &raw); err != nil {
		return err
	}
	s.GameID = raw.GameID
	s.PlayerID = raw.PlayerID
	if raw.Entries == nil {
		s.Entries = nil
		return nil
	}
	entries := make([]string, len(raw.Entries))
	for i, p := range raw.Entries {
		if p == nil {
			return fmt.Errorf("entries[%d] must be a string, not null", i)
		}
		entries[i] = *p
	}
	s.Entries = entries
	return nil
}

// Validate checks submission IDs and entry bounds (<=16 entries, each <=120 runes).
func (s *ConnectionTurnSubmission) Validate() error {
	gid, err := ValidateGameID(s.GameID)
	if err != nil {
		return err
	}
	pid, err := ValidatePlayerID(s.PlayerID)
	if err != nil {
		return err
	}
	if s.Entries == nil {
		return fmt.Errorf("entries is required")
	}
	if len(s.Entries) > 16 {
		return fmt.Errorf("entries must contain at most 16 items")
	}
	for _, entry := range s.Entries {
		if len([]rune(entry)) > 120 {
			return fmt.Errorf("Each submitted entry must be 120 characters or fewer")
		}
	}
	s.GameID = gid
	s.PlayerID = pid
	return nil
}

// ConnectionTurn records the server evaluation of a submitted turn.
type ConnectionTurn struct {
	GameID            string      `json:"game_id"`
	PlayerID          string      `json:"player_id"`
	Entries           []string    `json:"entries"`
	Timestamp         string      `json:"timestamp"`
	TurnNumber        int         `json:"turn_number"`
	Match             bool        `json:"match"`
	Difficulty        *Difficulty `json:"difficulty"`
	Description       *string     `json:"description"`
	Explanation       *string     `json:"explanation"`
	OneAway           bool        `json:"one_away"`
	Repeat            bool        `json:"repeat"`
	InvalidLength     bool        `json:"invalid_length"`
	InvalidEntry      bool        `json:"invalid_entry"`
	InvalidUniqueness bool        `json:"invalid_uniqueness"`
}

// ToMap converts ConnectionTurn to a Firestore-compatible map.
func (t *ConnectionTurn) ToMap() map[string]any {
	ts := t.Timestamp
	if ts == "" {
		ts = NowTimestamp()
	} else if parsed, err := ParseTimestamp(ts); err == nil {
		ts = FormatTimestamp(parsed)
	}
	var diff any
	if t.Difficulty != nil {
		diff = string(*t.Difficulty)
	}
	var desc any
	if t.Description != nil {
		desc = *t.Description
	}
	var exp any
	if t.Explanation != nil {
		exp = *t.Explanation
	}
	return map[string]any{
		"game_id":            t.GameID,
		"player_id":          t.PlayerID,
		"entries":            CloneStrings(t.Entries),
		"timestamp":          ts,
		"turn_number":        t.TurnNumber,
		"match":              t.Match,
		"difficulty":         diff,
		"description":        desc,
		"explanation":        exp,
		"one_away":           t.OneAway,
		"repeat":             t.Repeat,
		"invalid_length":     t.InvalidLength,
		"invalid_entry":      t.InvalidEntry,
		"invalid_uniqueness": t.InvalidUniqueness,
	}
}

// LoadGameStateFromDB reads players/{playerID}/games/{gameID}.
func LoadGameStateFromDB(ctx context.Context, client *firestore.Client, limiter Limiter, cfg *settings.Settings, playerID, gameID string) (*GameState, error) {
	if err := WaitLimiter(ctx, limiter); err != nil {
		return nil, fmt.Errorf("%w: %v", ErrDatabase, err)
	}
	snap, err := client.Collection("players").Doc(playerID).Collection("games").Doc(gameID).Get(ctx)
	if err != nil {
		if errors.Is(MapFirestoreErr(err), ErrDocumentNotFound) {
			return nil, fmt.Errorf("%w: game state for game '%s' does not exist", ErrDocumentNotFound, SafeLogValue(gameID))
		}
		return nil, fmt.Errorf("%w: failed to read game state: %v", ErrDatabase, err)
	}
	if !snap.Exists() {
		return nil, fmt.Errorf("%w: game state for game '%s' does not exist", ErrDocumentNotFound, SafeLogValue(gameID))
	}
	gs, err := GameStateFromMap(snap.Data(), cfg)
	if err != nil {
		return nil, fmt.Errorf("%w: %v", ErrDocumentValidation, err)
	}
	return gs, nil
}

// CreateGameStateInDB atomically creates players/{playerID}/games/{gameID}.
func CreateGameStateInDB(ctx context.Context, client *firestore.Client, limiter Limiter, gs *GameState) error {
	if err := WaitLimiter(ctx, limiter); err != nil {
		return fmt.Errorf("%w: %v", ErrDatabase, err)
	}
	_, err := client.Collection("players").Doc(gs.PlayerID).Collection("games").Doc(gs.GameID).Create(ctx, gs.ToMap())
	if err != nil {
		if errors.Is(MapFirestoreErr(err), ErrAlreadyExists) {
			return ErrAlreadyExists
		}
		return fmt.Errorf("%w: failed to create game state: %v", ErrDatabase, err)
	}
	return nil
}
