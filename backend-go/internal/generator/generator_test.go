package generator

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"log/slog"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/walkernr/connections/backend-go/internal/api"
	"github.com/walkernr/connections/backend-go/internal/schemas"
	"github.com/walkernr/connections/backend-go/internal/settings"
	"google.golang.org/genai"
)

func genTestSettings(t *testing.T) *settings.Settings {
	t.Helper()
	cfg, err := settings.LoadFrom("", func(k string) (string, bool) {
		if k == "GCLOUD_PROJECT" {
			return "test-project", true
		}
		return "", false
	})
	if err != nil {
		t.Fatal(err)
	}
	return cfg
}

type fakeModel struct {
	fn func(ctx context.Context, model string, contents []*genai.Content, config *genai.GenerateContentConfig) (*genai.GenerateContentResponse, error)
}

func (f *fakeModel) GenerateContent(ctx context.Context, model string, contents []*genai.Content, config *genai.GenerateContentConfig) (*genai.GenerateContentResponse, error) {
	return f.fn(ctx, model, contents, config)
}

type fakeGenStore struct {
	savedGames []*schemas.Game
	increments []string
	ensureErr  error
}

func (s *fakeGenStore) EnsurePlayerExists(_ context.Context, _ string) error { return s.ensureErr }
func (s *fakeGenStore) SaveGame(_ context.Context, g *schemas.Game) error {
	s.savedGames = append(s.savedGames, g)
	return nil
}
func (s *fakeGenStore) IncrementPlayerGamesCreated(_ context.Context, pid string) error {
	s.increments = append(s.increments, pid)
	return nil
}

func validPayload() []map[string]any {
	return []map[string]any{
		{"difficulty": "STRAIGHTFORWARD", "description": "PRECIPITATION", "explanation": "Forms of weather", "entries": []string{"RAIN", "SNOW", "SLEET", "HAIL"}},
		{"difficulty": "CHALLENGING", "description": "PLANETS", "explanation": "Solar system", "entries": []string{"MARS", "VENUS", "EARTH", "SATURN"}},
		{"difficulty": "SUBTLE", "description": "COLORS", "explanation": "Basic hues", "entries": []string{"RED", "BLUE", "GREEN", "AMBER"}},
		{"difficulty": "TRICKY", "description": "METALS", "explanation": "Chemical elements", "entries": []string{"GOLD", "IRON", "ZINC", "LEAD"}},
	}
}

func textResponse(text string) *genai.GenerateContentResponse {
	return &genai.GenerateContentResponse{
		Candidates: []*genai.Candidate{
			{Content: &genai.Content{Parts: []*genai.Part{genai.NewPartFromText(text)}}},
		},
	}
}

func TestBundledExamplesAndThinkingMatrix(t *testing.T) {
	cfg := genTestSettings(t)
	exPath := filepath.Join("..", "..", "..", "backend", "api", "src", "api", "resources", "examples.json")
	examples, err := api.LoadExamples(exPath, cfg)
	if err != nil {
		t.Fatalf("failed to load bundled examples: %v", err)
	}
	if len(examples) != 100 {
		t.Fatalf("expected 100 bundled examples, got %d", len(examples))
	}

	cases := []struct {
		model, req, want string
	}{
		{"gemini-4-hydrogen", "MINIMAL", "LOW"},
		{"gemini-4-hydrogen", "XHIGH", "XHIGH"},
		{"gemini-4-neon", "XHIGH", "XHIGH"},
		{"gemini-4-carbon", "XHIGH", "HIGH"},
		{"gemini-3.1-pro-preview", "MINIMAL", "LOW"},
		{"gemini-3-flash-preview", "MINIMAL", "MINIMAL"},
		{"gemini-3-flash-preview", "XHIGH", "HIGH"},
	}
	for _, tc := range cases {
		got, _ := ResolveThinkingLevel(tc.model, tc.req)
		if got != tc.want {
			t.Errorf("ResolveThinkingLevel(%q, %q) = %q, want %q", tc.model, tc.req, got, tc.want)
		}
	}
}

func TestCreateGameRetryFencedJSONAndNoAnswerLeak(t *testing.T) {
	cfg := genTestSettings(t)
	dup := validPayload()
	dup[1]["entries"] = []string{"hail", "VENUS", "EARTH", "SATURN"}
	dupBytes, _ := json.Marshal(dup)
	goodBytes, _ := json.Marshal(validPayload())

	calls := 0
	model := &fakeModel{
		fn: func(_ context.Context, _ string, _ []*genai.Content, config *genai.GenerateContentConfig) (*genai.GenerateContentResponse, error) {
			if config.ThinkingConfig.IncludeThoughts {
				t.Error("expected IncludeThoughts=false")
			}
			calls++
			if calls == 1 {
				return textResponse(string(dupBytes)), nil
			}
			return textResponse("```json\n" + string(goodBytes) + "\n```"), nil
		},
	}
	store := &fakeGenStore{}
	taboo := NewRecentCategories(80)
	gen := &GameGenerator{
		Store:            store,
		Model:            model,
		Cfg:              cfg,
		RecentCategories: taboo,
	}
	req := schemas.CreateGameRequest{
		PlayerID:                   "tester",
		ModelName:                  "gemini-4-hydrogen",
		ModelThinkingLevel:         "LOW",
		ModelGenerationTemperature: 1.0,
		MaxCreationRetries:         2,
		NConnections:               4,
		NEntries:                   4,
		MaxMistakes:                4,
	}

	var events []schemas.CreateGameEvent
	err := gen.CreateGame(context.Background(), req, func(ev schemas.CreateGameEvent) error {
		events = append(events, ev)
		return nil
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	var statuses, retries []string
	var results []*schemas.CreatedGameSummary
	for _, ev := range events {
		switch ev.Type {
		case "status":
			statuses = append(statuses, *ev.Message)
		case "retry":
			retries = append(retries, *ev.Message)
		case "result":
			results = append(results, ev.Data)
		}
	}
	if len(statuses) == 0 || statuses[0] != "Consulting the Game Master" {
		t.Fatalf("unexpected statuses: %v", statuses)
	}
	if len(retries) != 1 || retries[0] != "Retrying · attempt 2 of 3" {
		t.Fatalf("unexpected retries: %v", retries)
	}
	if len(results) != 1 {
		t.Fatalf("expected 1 result event, got %d", len(results))
	}
	rawResult, _ := json.Marshal(results[0])
	if strings.Contains(string(rawResult), "true_connections") {
		t.Fatalf("SSE result leaked true_connections: %s", rawResult)
	}
	if len(store.savedGames) != 1 || len(store.increments) != 1 || store.increments[0] != "tester" {
		t.Fatalf("unexpected persistence calls: saved=%d inc=%v", len(store.savedGames), store.increments)
	}
	if taboo.Len() != 4 {
		t.Fatalf("expected 4 taboo categories appended, got %d", taboo.Len())
	}
}

func TestCreateGameAbortsOn4xxAndCancelsOnDisconnect(t *testing.T) {
	cfg := genTestSettings(t)
	calls := 0
	model := &fakeModel{
		fn: func(_ context.Context, _ string, _ []*genai.Content, _ *genai.GenerateContentConfig) (*genai.GenerateContentResponse, error) {
			calls++
			return nil, genai.APIError{Code: 400, Message: "invalid argument"}
		},
	}
	gen := &GameGenerator{Store: &fakeGenStore{}, Model: model, Cfg: cfg, RecentCategories: NewRecentCategories(10)}
	req := schemas.CreateGameRequest{PlayerID: "tester", ModelName: "gemini-4-hydrogen", MaxCreationRetries: 3, NConnections: 4, NEntries: 4, MaxMistakes: 4}
	var sawError bool
	_ = gen.CreateGame(context.Background(), req, func(ev schemas.CreateGameEvent) error {
		if ev.Type == "error" {
			sawError = true
		}
		return nil
	})
	if calls != 1 || !sawError {
		t.Fatalf("expected immediate abort on 400 (calls=%d sawError=%v)", calls, sawError)
	}

	// Verify context cancellation stops waiting cleanly.
	cancelled := make(chan struct{})
	slowModel := &fakeModel{
		fn: func(ctx context.Context, _ string, _ []*genai.Content, _ *genai.GenerateContentConfig) (*genai.GenerateContentResponse, error) {
			<-ctx.Done()
			close(cancelled)
			return nil, ctx.Err()
		},
	}
	gen.Model = slowModel
	ctx, cancel := context.WithTimeout(context.Background(), 50*time.Millisecond)
	defer cancel()
	err := gen.CreateGame(ctx, req, func(schemas.CreateGameEvent) error { return nil })
	if !errors.Is(err, context.DeadlineExceeded) && !errors.Is(err, context.Canceled) {
		t.Fatalf("expected cancellation error, got %v", err)
	}
	select {
	case <-cancelled:
	case <-time.After(time.Second):
		t.Fatal("in-flight model call was not cancelled on caller disconnect")
	}
}

func TestGeneratorParityEdgeCasesAndRetryOptions(t *testing.T) {
	if _, err := parseConnectionsFromResponse(textResponse("null")); err == nil || !strings.Contains(err.Error(), "list") {
		t.Fatalf("expected parse error for literal null JSON, got %v", err)
	}
	if _, err := parseConnectionsFromResponse(&genai.GenerateContentResponse{Candidates: []*genai.Candidate{nil}}); err == nil {
		t.Fatal("expected error without panic for nil Candidate[0]")
	}

	if got := SanitizePromptCategory("  ## \u00a0Hello\u00a0\u00a0World`  ", 80); got != "Hello World" {
		t.Fatalf("unexpected SanitizePromptCategory: %q", got)
	}
	dupGame := &schemas.Game{
		TrueConnections: []schemas.TrueConnection{
			{Entries: []string{"\x1cAPPLE", "apple\u00a0"}},
		},
	}
	if !CheckDuplicates(dupGame) {
		t.Fatal("expected CheckDuplicates to trim Python whitespace")
	}

	// Empty explanation normalizes to nil; whitespace-only trims to "" pointer; empty candidates log search unused.
	cfg := genTestSettings(t)
	payload := validPayload()
	payload[0]["explanation"] = ""
	payload[1]["explanation"] = "   "
	payloadBytes, _ := json.Marshal(payload)

	var logBuf bytes.Buffer
	prev := slog.Default()
	slog.SetDefault(slog.New(slog.NewTextHandler(&logBuf, nil)))
	defer slog.SetDefault(prev)

	call := 0
	store := &fakeGenStore{}
	gen := &GameGenerator{
		Store: store,
		Model: &fakeModel{
			fn: func(context.Context, string, []*genai.Content, *genai.GenerateContentConfig) (*genai.GenerateContentResponse, error) {
				call++
				if call == 1 {
					return &genai.GenerateContentResponse{Candidates: nil}, nil
				}
				return textResponse(string(payloadBytes)), nil
			},
		},
		Cfg:              cfg,
		RecentCategories: NewRecentCategories(10),
	}
	req := schemas.CreateGameRequest{
		PlayerID:           "tester",
		ModelName:          "gemini-4-hydrogen",
		MaxCreationRetries: 1,
		NConnections:       4,
		NEntries:           4,
		MaxMistakes:        4,
		UseGoogleSearch:    true,
	}
	if err := gen.CreateGame(context.Background(), req, func(schemas.CreateGameEvent) error { return nil }); err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(logBuf.String(), "Google Search enabled but not utilized") {
		t.Fatalf("expected unused search log for empty candidates, got %s", logBuf.String())
	}
	if len(store.savedGames) != 1 {
		t.Fatalf("expected 1 saved game, got %d", len(store.savedGames))
	}
	if store.savedGames[0].TrueConnections[0].Explanation != nil {
		t.Fatalf("expected empty explanation to normalize to nil, got %q", *store.savedGames[0].TrueConnections[0].Explanation)
	}
	if store.savedGames[0].TrueConnections[1].Explanation == nil || *store.savedGames[0].TrueConnections[1].Explanation != "" {
		t.Fatalf("expected whitespace-only explanation to trim to empty string pointer, got %v", store.savedGames[0].TrueConnections[1].Explanation)
	}

	// BuildHTTPRetryOptions mapping.
	if BuildHTTPRetryOptions(nil) != nil {
		t.Fatal("expected nil retry options for nil cfg")
	}
	ro := BuildHTTPRetryOptions(cfg)
	if ro == nil || *ro.Attempts != int32(cfg.ModelRetryAttempts) || *ro.InitialDelay != cfg.ModelRetryInitialDelay ||
		*ro.MaxDelay != cfg.ModelRetryMaxDelay || *ro.ExpBase != cfg.ModelRetryExpBase || *ro.Jitter != cfg.ModelRetryJitter ||
		len(ro.HTTPStatusCodes) != len(cfg.ModelRetryStatusCodes) {
		t.Fatalf("unexpected BuildHTTPRetryOptions: %+v", ro)
	}

	// LoadExamples skips non-object elements.
	tmpFile := filepath.Join(t.TempDir(), "examples.json")
	mixed := `[null, "comment", 123, {"date":"2025-05-01","answers":[{"level":0,"group":"G0","members":["A1","A2"]},{"level":1,"group":"G1","members":["B1","B2"]}]}]`
	if err := os.WriteFile(tmpFile, []byte(mixed), 0o600); err != nil {
		t.Fatal(err)
	}
	loaded, err := api.LoadExamples(tmpFile, cfg)
	if err != nil || len(loaded) != 1 {
		t.Fatalf("expected 1 loaded game from mixed JSON array, got %d err=%v", len(loaded), err)
	}
}
