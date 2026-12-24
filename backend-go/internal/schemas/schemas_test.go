package schemas

import (
	"encoding/json"
	"strings"
	"testing"
	"time"

	"github.com/walkernr/connections/backend-go/internal/settings"
)

func opt[T any](v T) Optional[T] {
	return Optional[T]{Set: true, Value: v}
}

func testSettings(t *testing.T) *settings.Settings {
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

func TestIDValidationAndFixedWidthTimestamps(t *testing.T) {
	for _, bad := range []string{"", " ", "..", ".", "__reserved__", "a/b", `a\b`, "a b", "bad\x00id", "has@symbol"} {
		if _, err := ValidateGameID(bad); err == nil {
			t.Errorf("expected ValidateGameID(%q) to fail", bad)
		}
	}
	if got, err := ValidateGameID("  abc-123_XYZ.1  "); err != nil || got != "abc-123_XYZ.1" {
		t.Fatalf("expected valid game ID, got %q, err=%v", got, err)
	}
	if got, err := ValidatePlayerID("alice@example.com"); err != nil || got != "alice@example.com" {
		t.Fatalf("expected email PlayerID to pass, got %q, err=%v", got, err)
	}
	for _, bad := range []string{"..", "__x__", "a/b", "has space"} {
		if _, err := ValidatePlayerID(bad); err == nil {
			t.Errorf("expected ValidatePlayerID(%q) to fail", bad)
		}
	}

	ts1, err := NormalizeTimestampValue("2026-01-01T00:00:00+00:00")
	if err != nil || ts1 != "2026-01-01T00:00:00.000000Z" {
		t.Fatalf("unexpected normalized ts1: %q (%v)", ts1, err)
	}
	ts2, err := NormalizeTimestampValue("2026-01-01T00:00:00.5Z")
	if err != nil || ts2 != "2026-01-01T00:00:00.500000Z" {
		t.Fatalf("unexpected normalized ts2: %q (%v)", ts2, err)
	}
	if !(ts1 < ts2) {
		t.Fatalf("expected fixed-width lexicographical ordering: %s < %s", ts1, ts2)
	}
}

func TestCreateGameRequestBoundsAndNYTFiltering(t *testing.T) {
	cfg := testSettings(t)
	pid := opt("alice@example.com")
	if _, err := (RawCreateGameRequest{PlayerID: pid, ModelName: opt("not-a-real-model")}).Validate(cfg); err == nil {
		t.Fatal("expected unsupported model to fail")
	}
	if _, err := (RawCreateGameRequest{PlayerID: pid, ModelGenerationTemperature: opt(2.5)}).Validate(cfg); err == nil {
		t.Fatal("expected temp > 2.0 to fail")
	}
	if _, err := (RawCreateGameRequest{PlayerID: pid, MaxCreationRetries: opt(9)}).Validate(cfg); err == nil {
		t.Fatal("expected max_creation_retries > 5 to fail")
	}
	if _, err := (RawCreateGameRequest{PlayerID: pid, Theme: opt(strings.Repeat("x", 151))}).Validate(cfg); err == nil {
		t.Fatal("expected theme > 150 chars to fail")
	}
	req, err := (RawCreateGameRequest{PlayerID: pid, Theme: opt("  Space\n\u00a0Exploration  ")}).Validate(cfg)
	if err != nil {
		t.Fatalf("unexpected validation error: %v", err)
	}
	if req.Theme == nil || *req.Theme != "Space Exploration" {
		t.Fatalf("unexpected cleaned theme: %v", req.Theme)
	}

	blankNYT := map[string]any{
		"date": "2025-04-01",
		"answers": []any{
			map[string]any{"level": 0, "group": "IMAGES", "members": []any{"", "A", "B", "C"}},
		},
	}
	if got, err := GameFromNYT(blankNYT, cfg); err != nil || got != nil {
		t.Fatalf("expected blank-entry NYT puzzle to be filtered out, got %+v err=%v", got, err)
	}
	validNYT := map[string]any{
		"date": "2025-04-02",
		"answers": []any{
			map[string]any{"level": 0, "group": "G0", "members": []string{"A1", "A2"}},
			map[string]any{"level": 3, "group": "G3", "members": []any{"B1", "B2"}},
		},
	}
	got, err := GameFromNYT(validNYT, cfg)
	if err != nil || got == nil || len(got.TrueConnections) != 2 || got.TrueConnections[1].Difficulty != DifficultyTricky {
		t.Fatalf("unexpected parsed NYT game: %+v err=%v", got, err)
	}
	badIDNYT := map[string]any{
		"date": "../bad",
		"answers": []any{
			map[string]any{"level": 0, "group": "G0", "members": []any{"A1", "A2"}},
		},
	}
	if _, err := GameFromNYT(badIDNYT, cfg); err == nil {
		t.Fatal("expected invalid NYT game_id to return error")
	}

	if MaskCreatorID("alice@example.com") != "alice" || MaskCreatorID("local-player") != "local-player" || MaskCreatorID("") != "player" {
		t.Fatal("unexpected MaskCreatorID behavior")
	}
}

func TestStrictNullsTimestampsAndNonNilSlices(t *testing.T) {
	cfg := testSettings(t)

	// Explicit JSON null rejected except model_thinking_level and theme.
	for _, raw := range []string{
		`{"player_id":null}`,
		`{"player_id":"p1","model_name":null}`,
		`{"player_id":"p1","model_generation_temperature":null}`,
		`{"player_id":"p1","max_creation_retries":null}`,
		`{"player_id":"p1","n_connections":null}`,
		`{"player_id":"p1","n_entries":null}`,
		`{"player_id":"p1","max_mistakes":null}`,
		`{"player_id":"p1","use_google_search":null}`,
	} {
		var r RawCreateGameRequest
		if err := json.Unmarshal([]byte(raw), &r); err != nil {
			t.Fatalf("unmarshal %s: %v", raw, err)
		}
		if _, err := r.Validate(cfg); err == nil {
			t.Errorf("expected explicit null in %s to fail validation", raw)
		}
	}
	var allowedNull RawCreateGameRequest
	if err := json.Unmarshal([]byte(`{"player_id":"p1","model_thinking_level":null,"theme":null}`), &allowedNull); err != nil {
		t.Fatal(err)
	}
	validated, err := allowedNull.Validate(cfg)
	if err != nil || validated.Theme != nil {
		t.Fatalf("expected null theme/thinking_level to succeed, got %+v err=%v", validated, err)
	}

	// ConnectionTurnSubmission rejects [null].
	var sub ConnectionTurnSubmission
	if err := json.Unmarshal([]byte(`{"game_id":"g1","player_id":"p1","entries":["A",null]}`), &sub); err == nil {
		t.Fatal("expected null entry inside entries array to fail")
	}

	// Winning GameState.ToMap writes non-nil empty slice (not Firestore NULL).
	gs := &GameState{
		GameGeneration: GameGeneration{
			GameID:        "g1",
			PlayerID:      "p1",
			Timestamp:     "2026-01-01T00:00:00.000000Z",
			CreationTries: 1,
		},
		Won:              true,
		RemainingEntries: nil,
	}
	m := gs.ToMap()
	rem, ok := m["remaining_entries"].([]string)
	if !ok || rem == nil || len(rem) != 0 {
		t.Fatalf("expected non-nil empty []string for remaining_entries, got %#v", m["remaining_entries"])
	}
	if _, err := GameStateFromMap(m, cfg); err != nil {
		t.Fatalf("GameStateFromMap round-trip failed: %v", err)
	}
	m["guess_history"] = nil
	if _, err := GameStateFromMap(m, cfg); err == nil {
		t.Fatal("expected explicit guess_history: null to fail")
	}
	if _, err := FalseConnectionFromMap(map[string]any{"entries": []any{"A"}, "one_away": "yes"}); err == nil {
		t.Fatal("expected non-bool one_away to fail")
	}
	if _, err := PlayerFromMap(map[string]any{"player_id": "p1", "timestamp": nil}); err == nil {
		t.Fatal("expected explicit player timestamp: null to fail")
	}

	// Expanded timestamp formats and nil rejection.
	for _, sample := range []string{
		"2026-01-02",
		"20260102T030405Z",
		"2026-01-02t03:04:05+0000",
		"2026-01-02t03:04:05z",
		"2026-01-02 03:04:05.1234567",
	} {
		if _, err := ParseTimestamp(sample); err != nil {
			t.Errorf("ParseTimestamp(%q) failed: %v", sample, err)
		}
	}
	if _, err := NormalizeTimestampValue(nil); err == nil {
		t.Fatal("expected NormalizeTimestampValue(nil) to fail")
	}
	if zeroTS, err := NormalizeTimestampValue(time.Time{}); err != nil || !strings.HasPrefix(zeroTS, "0001-01-01") {
		t.Fatalf("expected zero time preserved, got %q err=%v", zeroTS, err)
	}
	if gotID, err := ValidateGameID("\u00a0\x1cabc\u00a0"); err != nil || gotID != "abc" {
		t.Fatalf("expected Python whitespace trimming on game ID, got %q err=%v", gotID, err)
	}
}
