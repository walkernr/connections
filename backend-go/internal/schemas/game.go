package schemas

import (
	"context"
	"errors"
	"fmt"
	"log/slog"
	"math"
	"slices"
	"strings"

	"cloud.google.com/go/firestore"
	"github.com/walkernr/connections/backend-go/internal/settings"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"
)

// ValidThinkingLevels lists all client-selectable thinking levels.
var ValidThinkingLevels = []string{"MINIMAL", "LOW", "MEDIUM", "HIGH", "XHIGH"}

// GameSettings captures puzzle generation parameters shared by requests, games, and states.
type GameSettings struct {
	ModelSettings
	MaxCreationRetries int     `json:"max_creation_retries"`
	NConnections       int     `json:"n_connections"`
	NEntries           int     `json:"n_entries"`
	MaxMistakes        int     `json:"max_mistakes"`
	Theme              *string `json:"theme"`
	UseGoogleSearch    bool    `json:"use_google_search"`
}

// GameGeneration contains public metadata for a generated game.
type GameGeneration struct {
	GameSettings
	GameID        string `json:"game_id"`
	PlayerID      string `json:"player_id"`
	Timestamp     string `json:"timestamp"`
	CreationTries int    `json:"creation_tries"`
}

// CreatedGameSummary is public metadata returned in SSE result events without revealing answers.
type CreatedGameSummary struct {
	GameGeneration
}

// Game represents a complete persisted Connections puzzle including true_connections.
type Game struct {
	GameGeneration
	TrueConnections []TrueConnection `json:"true_connections"`
}

// ValidateExampleConnections checks that an example puzzle has uniform, non-empty, unique entries.
func ValidateExampleConnections(connections []TrueConnection) bool {
	if len(connections) == 0 {
		return false
	}
	expectedLen := len(connections[0].Entries)
	if expectedLen < 2 {
		return false
	}
	seen := make(map[string]struct{}, len(connections)*expectedLen)
	for _, conn := range connections {
		if strings.TrimSpace(conn.Description) == "" {
			return false
		}
		if len(conn.Entries) != expectedLen {
			return false
		}
		for _, entry := range conn.Entries {
			norm := strings.ToUpper(strings.TrimSpace(entry))
			if norm == "" {
				return false
			}
			if _, dup := seen[norm]; dup {
				return false
			}
			seen[norm] = struct{}{}
		}
	}
	return true
}

func defaultGameSettings(cfg *settings.Settings) GameSettings {
	return GameSettings{
		ModelSettings: ModelSettings{
			ModelName:                  cfg.ModelName,
			ModelThinkingLevel:         cfg.ModelThinkingLevel,
			ModelGenerationTemperature: cfg.ModelGenerationTemperature,
		},
		MaxCreationRetries: cfg.MaxCreationRetries,
		NConnections:       cfg.NConnections,
		NEntries:           cfg.NEntries,
		MaxMistakes:        cfg.MaxMistakes,
		Theme:              nil,
		UseGoogleSearch:    false,
	}
}

func gameGenerationFromMap(m map[string]any, cfg *settings.Settings) (GameGeneration, error) {
	if m == nil {
		return GameGeneration{}, fmt.Errorf("document is empty")
	}
	defs := defaultGameSettings(cfg)

	rawPlayer, ok := m["player_id"].(string)
	if !ok {
		return GameGeneration{}, fmt.Errorf("missing player_id")
	}
	playerID, err := ValidatePlayerID(rawPlayer)
	if err != nil {
		return GameGeneration{}, err
	}
	rawGameID, ok := m["game_id"].(string)
	if !ok {
		return GameGeneration{}, fmt.Errorf("missing game_id")
	}
	gameID, err := ValidateGameID(rawGameID)
	if err != nil {
		return GameGeneration{}, err
	}

	ts := NowTimestamp()
	if rawTS, exists := m["timestamp"]; exists {
		var err error
		ts, err = NormalizeTimestampValue(rawTS)
		if err != nil {
			return GameGeneration{}, fmt.Errorf("timestamp: %w", err)
		}
	}
	modelName, err := toStringDefault(m, "model_name", defs.ModelName, false)
	if err != nil {
		return GameGeneration{}, err
	}
	thinkingLevel, err := toStringDefault(m, "model_thinking_level", defs.ModelThinkingLevel, true)
	if err != nil {
		return GameGeneration{}, err
	}
	temp, err := toFloatDefault(m, "model_generation_temperature", defs.ModelGenerationTemperature)
	if err != nil {
		return GameGeneration{}, err
	}
	maxRetries, err := toIntDefault(m, "max_creation_retries", defs.MaxCreationRetries)
	if err != nil {
		return GameGeneration{}, err
	}
	nConn, err := toIntDefault(m, "n_connections", defs.NConnections)
	if err != nil {
		return GameGeneration{}, err
	}
	nEntries, err := toIntDefault(m, "n_entries", defs.NEntries)
	if err != nil {
		return GameGeneration{}, err
	}
	maxMistakes, err := toIntDefault(m, "max_mistakes", defs.MaxMistakes)
	if err != nil {
		return GameGeneration{}, err
	}
	creationTries, err := toIntDefault(m, "creation_tries", 1)
	if err != nil {
		return GameGeneration{}, err
	}
	if creationTries < 1 {
		return GameGeneration{}, fmt.Errorf("creation_tries must be >= 1")
	}
	var theme *string
	if rawTheme, exists := m["theme"]; exists && rawTheme != nil {
		tsStr, ok := rawTheme.(string)
		if !ok {
			return GameGeneration{}, fmt.Errorf("theme must be a string")
		}
		theme = &tsStr
	}
	useSearch, err := toBoolDefault(m, "use_google_search", false)
	if err != nil {
		return GameGeneration{}, err
	}

	return GameGeneration{
		GameSettings: GameSettings{
			ModelSettings: ModelSettings{
				ModelName:                  modelName,
				ModelThinkingLevel:         thinkingLevel,
				ModelGenerationTemperature: temp,
			},
			MaxCreationRetries: maxRetries,
			NConnections:       nConn,
			NEntries:           nEntries,
			MaxMistakes:        maxMistakes,
			Theme:              theme,
			UseGoogleSearch:    useSearch,
		},
		GameID:        gameID,
		PlayerID:      playerID,
		Timestamp:     ts,
		CreationTries: creationTries,
	}, nil
}

func (g GameGeneration) toBaseMap() map[string]any {
	ts := g.Timestamp
	if ts == "" {
		ts = NowTimestamp()
	} else if parsed, err := ParseTimestamp(ts); err == nil {
		ts = FormatTimestamp(parsed)
	}
	var theme any
	if g.Theme != nil {
		theme = *g.Theme
	}
	return map[string]any{
		"model_name":                   g.ModelName,
		"model_thinking_level":         g.ModelThinkingLevel,
		"model_generation_temperature": g.ModelGenerationTemperature,
		"max_creation_retries":         g.MaxCreationRetries,
		"n_connections":                g.NConnections,
		"n_entries":                    g.NEntries,
		"max_mistakes":                 g.MaxMistakes,
		"theme":                        theme,
		"use_google_search":            g.UseGoogleSearch,
		"game_id":                      g.GameID,
		"player_id":                    g.PlayerID,
		"timestamp":                    ts,
		"creation_tries":               g.CreationTries,
	}
}

// GameFromMap validates and parses a Game from a Firestore or JSON map.
func GameFromMap(m map[string]any, cfg *settings.Settings) (*Game, error) {
	gen, err := gameGenerationFromMap(m, cfg)
	if err != nil {
		return nil, err
	}
	conns, err := parseTrueConnectionsField(m["true_connections"])
	if err != nil {
		return nil, err
	}
	return &Game{
		GameGeneration:  gen,
		TrueConnections: conns,
	}, nil
}

func parseTrueConnectionsField(v any) ([]TrueConnection, error) {
	if v == nil {
		return []TrueConnection{}, nil
	}
	rawList, ok := v.([]any)
	if !ok {
		return nil, fmt.Errorf("true_connections must be a list")
	}
	out := make([]TrueConnection, 0, len(rawList))
	for _, item := range rawList {
		cm, ok := item.(map[string]any)
		if !ok {
			return nil, fmt.Errorf("true_connections element must be an object")
		}
		tc, err := TrueConnectionFromMap(cm)
		if err != nil {
			return nil, err
		}
		out = append(out, tc)
	}
	return out, nil
}

// ToMap converts a Game into a Firestore-compatible map.
func (g *Game) ToMap() map[string]any {
	m := g.GameGeneration.toBaseMap()
	conns := make([]any, 0, len(g.TrueConnections))
	for _, c := range g.TrueConnections {
		conns = append(conns, c.ToMap())
	}
	m["true_connections"] = conns
	return m
}

// Summary returns CreatedGameSummary without true_connections.
func (g *Game) Summary() CreatedGameSummary {
	return CreatedGameSummary{GameGeneration: g.GameGeneration}
}

// GameFromNYT parses an Eyefyre NYT archive entry into a Game (returning nil if answers are invalid,
// or an error if the resulting game_id fails validation, matching Python).
func GameFromNYT(example map[string]any, cfg *settings.Settings) (*Game, error) {
	if example == nil {
		return nil, nil
	}
	answers, ok := example["answers"].([]any)
	if !ok || len(answers) == 0 {
		return nil, nil
	}
	conns := make([]TrueConnection, 0, len(answers))
	for _, raw := range answers {
		am, ok := raw.(map[string]any)
		if !ok {
			return nil, nil
		}
		tc, err := TrueConnectionFromNYT(am)
		if err != nil {
			return nil, nil
		}
		conns = append(conns, tc)
	}
	if !ValidateExampleConnections(conns) {
		return nil, nil
	}
	gameID := nonFalsyIDFromAny(example["date"])
	if gameID == "" {
		gameID = nonFalsyIDFromAny(example["id"])
	}
	if gameID == "" {
		gameID = "nyt-example"
	}
	cleanedID, err := ValidateGameID(gameID)
	if err != nil {
		return nil, err
	}
	return &Game{
		GameGeneration: GameGeneration{
			GameSettings:  defaultGameSettings(cfg),
			PlayerID:      "nyt-archive",
			GameID:        cleanedID,
			Timestamp:     NowTimestamp(),
			CreationTries: 1,
		},
		TrueConnections: conns,
	}, nil
}

// GameFromExample auto-detects native schema ("true_connections") or NYT archive ("answers").
func GameFromExample(example map[string]any, index int, cfg *settings.Settings) (*Game, error) {
	if example == nil {
		return nil, nil
	}
	if rawConns, exists := example["true_connections"]; exists {
		parsed, err := parseTrueConnectionsField(rawConns)
		if err != nil {
			return nil, nil
		}
		cleaned := make([]TrueConnection, 0, len(parsed))
		for _, conn := range parsed {
			entries := make([]string, 0, len(conn.Entries))
			for _, e := range conn.Entries {
				entries = append(entries, strings.TrimSpace(e))
			}
			cleaned = append(cleaned, TrueConnection{
				Difficulty:  conn.Difficulty,
				Description: strings.TrimSpace(conn.Description),
				Explanation: conn.Explanation,
				Entries:     entries,
			})
		}
		if !ValidateExampleConnections(cleaned) {
			return nil, nil
		}
		playerID := "example-archive"
		if rawPID, hasPID := example["player_id"]; hasPID && rawPID != nil {
			s, ok := rawPID.(string)
			if !ok {
				return nil, fmt.Errorf("player_id must be a string")
			}
			if s != "" {
				playerID = s
			}
		}
		validPlayerID, err := ValidatePlayerID(playerID)
		if err != nil {
			return nil, err
		}
		gameID := nonFalsyIDFromAny(example["game_id"])
		if gameID == "" {
			gameID = nonFalsyIDFromAny(example["id"])
		}
		if gameID == "" {
			gameID = fmt.Sprintf("example-%d", index+1)
		}
		validGameID, err := ValidateGameID(gameID)
		if err != nil {
			return nil, err
		}
		return &Game{
			GameGeneration: GameGeneration{
				GameSettings:  defaultGameSettings(cfg),
				PlayerID:      validPlayerID,
				GameID:        validGameID,
				Timestamp:     NowTimestamp(),
				CreationTries: 1,
			},
			TrueConnections: cleaned,
		}, nil
	}
	if _, exists := example["answers"]; exists {
		return GameFromNYT(example, cfg)
	}
	return nil, fmt.Errorf("unsupported example format: expected 'true_connections' (native) or 'answers' (NYT archive)")
}

// CreateGameRequest represents the validated client payload for POST /api/game/create.
type CreateGameRequest struct {
	PlayerID                   string  `json:"player_id"`
	ModelName                  string  `json:"model_name"`
	ModelThinkingLevel         string  `json:"model_thinking_level"`
	ModelGenerationTemperature float64 `json:"model_generation_temperature"`
	MaxCreationRetries         int     `json:"max_creation_retries"`
	NConnections               int     `json:"n_connections"`
	NEntries                   int     `json:"n_entries"`
	MaxMistakes                int     `json:"max_mistakes"`
	Theme                      *string `json:"theme"`
	UseGoogleSearch            bool    `json:"use_google_search"`
}

// RawCreateGameRequest distinguishes omitted fields (server default) from explicit null
// (rejected except for model_thinking_level and theme, matching Python Pydantic).
type RawCreateGameRequest struct {
	PlayerID                   Optional[string]  `json:"player_id"`
	ModelName                  Optional[string]  `json:"model_name"`
	ModelThinkingLevel         Optional[string]  `json:"model_thinking_level"`
	ModelGenerationTemperature Optional[float64] `json:"model_generation_temperature"`
	MaxCreationRetries         Optional[int]     `json:"max_creation_retries"`
	NConnections               Optional[int]     `json:"n_connections"`
	NEntries                   Optional[int]     `json:"n_entries"`
	MaxMistakes                Optional[int]     `json:"max_mistakes"`
	Theme                      Optional[string]  `json:"theme"`
	UseGoogleSearch            Optional[bool]    `json:"use_google_search"`
}

// Validate applies server defaults and strict bounds to a RawCreateGameRequest.
func (r RawCreateGameRequest) Validate(cfg *settings.Settings) (CreateGameRequest, error) {
	if !r.PlayerID.Set || r.PlayerID.Null {
		return CreateGameRequest{}, fmt.Errorf("player_id is required")
	}
	playerID, err := ValidatePlayerID(r.PlayerID.Value)
	if err != nil {
		return CreateGameRequest{}, err
	}

	modelName := cfg.ModelName
	if r.ModelName.Set {
		if r.ModelName.Null {
			return CreateGameRequest{}, fmt.Errorf("model_name must be a string, not null")
		}
		modelName = strings.TrimSpace(r.ModelName.Value)
	}
	if !slices.Contains(cfg.AllowedModels, modelName) {
		return CreateGameRequest{}, fmt.Errorf("Unsupported model '%s'. Allowed models: %s", modelName, strings.Join(cfg.AllowedModels, ", "))
	}

	thinking := strings.ToUpper(strings.TrimSpace(cfg.ModelThinkingLevel))
	if r.ModelThinkingLevel.Set && !r.ModelThinkingLevel.Null && strings.TrimSpace(r.ModelThinkingLevel.Value) != "" {
		thinking = strings.ToUpper(strings.TrimSpace(r.ModelThinkingLevel.Value))
	}
	if !slices.Contains(ValidThinkingLevels, thinking) {
		return CreateGameRequest{}, fmt.Errorf("invalid model_thinking_level '%s'", thinking)
	}

	temp := cfg.ModelGenerationTemperature
	if r.ModelGenerationTemperature.Set {
		if r.ModelGenerationTemperature.Null {
			return CreateGameRequest{}, fmt.Errorf("model_generation_temperature must be a number, not null")
		}
		temp = r.ModelGenerationTemperature.Value
	}
	if math.IsNaN(temp) || math.IsInf(temp, 0) || temp < 0.0 || temp > 2.0 {
		return CreateGameRequest{}, fmt.Errorf("model_generation_temperature must be finite and between 0.0 and 2.0")
	}

	maxRetries := cfg.MaxCreationRetries
	if r.MaxCreationRetries.Set {
		if r.MaxCreationRetries.Null {
			return CreateGameRequest{}, fmt.Errorf("max_creation_retries must be an integer, not null")
		}
		maxRetries = r.MaxCreationRetries.Value
	}
	if maxRetries < 0 || maxRetries > 5 {
		return CreateGameRequest{}, fmt.Errorf("max_creation_retries must be between 0 and 5")
	}

	nConn := cfg.NConnections
	if r.NConnections.Set {
		if r.NConnections.Null {
			return CreateGameRequest{}, fmt.Errorf("n_connections must be an integer, not null")
		}
		nConn = r.NConnections.Value
	}
	if nConn < 2 || nConn > 4 {
		return CreateGameRequest{}, fmt.Errorf("n_connections must be between 2 and 4")
	}

	nEntries := cfg.NEntries
	if r.NEntries.Set {
		if r.NEntries.Null {
			return CreateGameRequest{}, fmt.Errorf("n_entries must be an integer, not null")
		}
		nEntries = r.NEntries.Value
	}
	if nEntries < 2 || nEntries > 6 {
		return CreateGameRequest{}, fmt.Errorf("n_entries must be between 2 and 6")
	}

	maxMistakes := cfg.MaxMistakes
	if r.MaxMistakes.Set {
		if r.MaxMistakes.Null {
			return CreateGameRequest{}, fmt.Errorf("max_mistakes must be an integer, not null")
		}
		maxMistakes = r.MaxMistakes.Value
	}
	if maxMistakes < 1 || maxMistakes > 10 {
		return CreateGameRequest{}, fmt.Errorf("max_mistakes must be between 1 and 10")
	}

	var theme *string
	if r.Theme.Set && !r.Theme.Null {
		cleaned := CollapseUnicodeSpaces(controlCharRe.ReplaceAllString(r.Theme.Value, " "))
		if cleaned != "" {
			if len([]rune(cleaned)) > 150 {
				return CreateGameRequest{}, fmt.Errorf("theme must be 150 characters or fewer")
			}
			theme = &cleaned
		}
	}

	useSearch := false
	if r.UseGoogleSearch.Set {
		if r.UseGoogleSearch.Null {
			return CreateGameRequest{}, fmt.Errorf("use_google_search must be a boolean, not null")
		}
		useSearch = r.UseGoogleSearch.Value
	}

	return CreateGameRequest{
		PlayerID:                   playerID,
		ModelName:                  modelName,
		ModelThinkingLevel:         thinking,
		ModelGenerationTemperature: temp,
		MaxCreationRetries:         maxRetries,
		NConnections:               nConn,
		NEntries:                   nEntries,
		MaxMistakes:                maxMistakes,
		Theme:                      theme,
		UseGoogleSearch:            useSearch,
	}, nil
}

// CreateGameEvent is emitted over POST /api/game/create as JSON + "\n\n".
type CreateGameEvent struct {
	Type    string              `json:"type"`
	Message *string             `json:"message"`
	Data    *CreatedGameSummary `json:"data"`
}

// MapFirestoreErr maps gRPC NotFound/AlreadyExists to domain errors.
func MapFirestoreErr(err error) error {
	if err == nil {
		return nil
	}
	switch status.Code(err) {
	case codes.NotFound:
		return ErrDocumentNotFound
	case codes.AlreadyExists:
		return ErrAlreadyExists
	default:
		return err
	}
}

// LoadGameFromDB reads and validates games/{gameID}.
func LoadGameFromDB(ctx context.Context, client *firestore.Client, limiter Limiter, cfg *settings.Settings, gameID string) (*Game, error) {
	safeID := SafeLogValue(gameID)
	slog.Info("Reading game from DB", "game_id", safeID)
	if err := WaitLimiter(ctx, limiter); err != nil {
		slog.Error("Failed to read game from DB", "game_id", safeID, "error", err)
		return nil, fmt.Errorf("%w: %v", ErrDatabase, err)
	}
	snap, err := client.Collection("games").Doc(gameID).Get(ctx)
	if err != nil {
		if errors.Is(MapFirestoreErr(err), ErrDocumentNotFound) {
			slog.Info("Game does not exist in DB", "game_id", safeID)
			return nil, fmt.Errorf("%w: game '%s' does not exist", ErrDocumentNotFound, safeID)
		}
		slog.Error("Failed to read game from DB", "game_id", safeID, "error", err)
		return nil, fmt.Errorf("%w: failed to read game: %v", ErrDatabase, err)
	}
	if !snap.Exists() {
		slog.Info("Game does not exist in DB", "game_id", safeID)
		return nil, fmt.Errorf("%w: game '%s' does not exist", ErrDocumentNotFound, safeID)
	}
	game, err := GameFromMap(snap.Data(), cfg)
	if err != nil {
		slog.Error("Failed to validate game from DB", "game_id", safeID, "error", err)
		return nil, fmt.Errorf("%w: %v", ErrDocumentValidation, err)
	}
	slog.Info("Successfully read game from DB", "game_id", safeID)
	return game, nil
}

// SaveGameToDB persists games/{gameID} with merge semantics.
func SaveGameToDB(ctx context.Context, client *firestore.Client, limiter Limiter, game *Game) error {
	safeID := SafeLogValue(game.GameID)
	slog.Info("Writing game to DB", "game_id", safeID)
	if err := WaitLimiter(ctx, limiter); err != nil {
		slog.Error("Failed to write game to DB", "game_id", safeID, "error", err)
		return fmt.Errorf("%w: %v", ErrDatabase, err)
	}
	_, err := client.Collection("games").Doc(game.GameID).Set(ctx, game.ToMap(), firestore.MergeAll)
	if err != nil {
		slog.Error("Failed to write game to DB", "game_id", safeID, "error", err)
		return fmt.Errorf("%w: failed to write game: %v", ErrDatabase, err)
	}
	return nil
}
