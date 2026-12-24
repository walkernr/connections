package session

import (
	"context"
	"errors"
	"fmt"
	"testing"

	"github.com/walkernr/connections/backend-go/internal/schemas"
)

type memStore struct {
	player     *schemas.Player
	game       *schemas.Game
	state      *schemas.GameState
	savedTurns []*schemas.ConnectionTurn
	stateErr   error
	createErr  error
}

func (m *memStore) LoadPlayer(_ context.Context, _ string) (*schemas.Player, error) {
	if m.player == nil {
		return nil, schemas.ErrDocumentNotFound
	}
	cp := *m.player
	return &cp, nil
}

func (m *memStore) LoadGame(_ context.Context, _ string) (*schemas.Game, error) {
	if m.game == nil {
		return nil, schemas.ErrDocumentNotFound
	}
	return m.game, nil
}

func (m *memStore) LoadGameState(_ context.Context, _, _ string) (*schemas.GameState, error) {
	if m.stateErr != nil {
		return nil, m.stateErr
	}
	if m.state == nil {
		return nil, schemas.ErrDocumentNotFound
	}
	cp := *m.state
	return &cp, nil
}

func (m *memStore) CreateGameState(_ context.Context, gs *schemas.GameState) error {
	if m.createErr != nil {
		return m.createErr
	}
	if m.state != nil {
		return schemas.ErrAlreadyExists
	}
	cp := *gs
	m.state = &cp
	return nil
}

func (m *memStore) RunTurnTransaction(
	_ context.Context,
	_, _ string,
	fn func(player *schemas.Player, existing *schemas.GameState) (*schemas.Player, *schemas.GameState, *schemas.ConnectionTurn, bool, error),
) (*schemas.GameState, error) {
	if m.player == nil {
		return nil, schemas.ErrDocumentNotFound
	}
	pCopy := *m.player
	var sCopy *schemas.GameState
	if m.state != nil {
		c := *m.state
		sCopy = &c
	}
	up, us, turn, changed, err := fn(&pCopy, sCopy)
	if err != nil {
		return nil, err
	}
	if changed {
		m.player = up
		m.state = us
		if turn != nil {
			m.savedTurns = append(m.savedTurns, turn)
		}
	}
	return us, nil
}

func sampleGame() *schemas.Game {
	return &schemas.Game{
		GameGeneration: schemas.GameGeneration{
			GameSettings: schemas.GameSettings{
				ModelSettings: schemas.ModelSettings{
					ModelName:                  "gemini-4-hydrogen",
					ModelThinkingLevel:         "LOW",
					ModelGenerationTemperature: 1.0,
				},
				NConnections: 4,
				NEntries:     4,
				MaxMistakes:  4,
			},
			GameID:        "game-1",
			PlayerID:      "creator",
			Timestamp:     schemas.NowTimestamp(),
			CreationTries: 1,
		},
		TrueConnections: []schemas.TrueConnection{
			{Difficulty: schemas.DifficultyStraightforward, Description: "CAT0", Entries: []string{"A1", "A2", "A3", "A4"}},
			{Difficulty: schemas.DifficultyChallenging, Description: "CAT1", Entries: []string{"B1", "B2", "B3", "B4"}},
			{Difficulty: schemas.DifficultySubtle, Description: "CAT2", Entries: []string{"C1", "C2", "C3", "C4"}},
			{Difficulty: schemas.DifficultyTricky, Description: "CAT3", Entries: []string{"D1", "D2", "D3", "D4"}},
		},
	}
}

func TestCheckMatchAndAntiCheat(t *testing.T) {
	game := sampleGame()
	tc, fc := CheckMatch(game, schemas.ConnectionTurnSubmission{Entries: []string{"A1", "A2", "A3", "A4"}})
	if tc == nil || fc != nil || tc.Description != "CAT0" {
		t.Fatalf("expected exact match, got tc=%+v fc=%+v", tc, fc)
	}
	tc, fc = CheckMatch(game, schemas.ConnectionTurnSubmission{Entries: []string{"A1", "A2", "A3", "B1"}})
	if tc != nil || fc == nil || !fc.OneAway {
		t.Fatalf("expected one-away, got tc=%+v fc=%+v", tc, fc)
	}
	tc, fc = CheckMatch(game, schemas.ConnectionTurnSubmission{Entries: []string{"A1", "A2", "B1", "C1"}})
	if tc != nil || fc == nil || fc.OneAway {
		t.Fatalf("expected plain miss, got tc=%+v fc=%+v", tc, fc)
	}

	// Duplicate/unknown entries cannot cheat or trigger one-away/match.
	store := &memStore{
		player: &schemas.Player{PlayerID: "p1", Timestamp: schemas.NowTimestamp()},
		game:   game,
	}
	sess := &Session{Store: store}
	ctx := context.Background()
	gs, err := sess.LoadOrStartGame(ctx, schemas.GameStateID{PlayerID: "p1", GameID: "game-1"})
	if err != nil || len(gs.RemainingEntries) != 16 {
		t.Fatalf("unexpected start state: %+v (%v)", gs, err)
	}

	for _, bad := range [][]string{
		{"A1", "A1", "A1", "A1"},
		{"A1", "A2"},
		{"NOPE1", "NOPE2", "NOPE3", "NOPE4"},
	} {
		gs, err = sess.SubmitTurn(ctx, schemas.ConnectionTurnSubmission{PlayerID: "p1", GameID: "game-1", Entries: bad})
		if err != nil {
			t.Fatalf("unexpected error on bad turn: %v", err)
		}
		if gs.TurnCount != 0 || gs.Mistakes != 0 || gs.Won {
			t.Fatalf("invalid turn mutated game state: %+v", gs)
		}
	}
	if store.player.InvalidSubmissions != 3 || len(store.savedTurns) != 0 {
		t.Fatalf("expected 3 invalid submissions and 0 saved turns, got invalid=%d saved=%d", store.player.InvalidSubmissions, len(store.savedTurns))
	}
}

func TestWinAndLossFlowsAndCompletedGuard(t *testing.T) {
	ctx := context.Background()
	game := sampleGame()
	store := &memStore{
		player: &schemas.Player{PlayerID: "p1", Timestamp: schemas.NowTimestamp()},
		game:   game,
	}
	sess := &Session{Store: store}

	// One-away wrong guess, then repeat wrong guess (no extra mistake/history).
	gs, err := sess.SubmitTurn(ctx, schemas.ConnectionTurnSubmission{PlayerID: "p1", GameID: "game-1", Entries: []string{"A1", "A2", "A3", "B1"}})
	if err != nil || gs.Mistakes != 1 || len(gs.GuessHistory) != 1 {
		t.Fatalf("expected 1 mistake, got %+v (%v)", gs, err)
	}
	gs, err = sess.SubmitTurn(ctx, schemas.ConnectionTurnSubmission{PlayerID: "p1", GameID: "game-1", Entries: []string{"B1", "A3", "A2", "A1"}})
	if err != nil || gs.Mistakes != 1 || len(gs.GuessHistory) != 1 || store.player.RepeatSubmissions != 1 {
		t.Fatalf("repeat should not increment mistake: gs=%+v player=%+v err=%v", gs, store.player, err)
	}

	// Solve Tricky first, then remaining 3.
	for _, grp := range [][]string{
		{"D1", "D2", "D3", "D4"},
		{"A1", "A2", "A3", "A4"},
		{"B1", "B2", "B3", "B4"},
		{"C1", "C2", "C3", "C4"},
	} {
		gs, err = sess.SubmitTurn(ctx, schemas.ConnectionTurnSubmission{PlayerID: "p1", GameID: "game-1", Entries: grp})
		if err != nil {
			t.Fatal(err)
		}
	}
	if !gs.Won || gs.Lost || len(gs.GuessHistory) != 5 {
		t.Fatalf("expected win with 5 guesses, got %+v", gs)
	}
	if store.player.GamesWon != 1 || store.player.TrickyFirst != 1 || store.player.OneMistake != 1 {
		t.Fatalf("unexpected win stats: %+v", store.player)
	}
	// Further turn on completed game is ignored.
	subsBefore := store.player.Submissions
	gs, err = sess.SubmitTurn(ctx, schemas.ConnectionTurnSubmission{PlayerID: "p1", GameID: "game-1", Entries: []string{"A1", "A2", "A3", "A4"}})
	if err != nil || store.player.Submissions != subsBefore || len(gs.GuessHistory) != 5 {
		t.Fatal("completed game guard failed")
	}

	// Loss flow with custom max_mistakes=4.
	lossStore := &memStore{
		player: &schemas.Player{PlayerID: "p2", Timestamp: schemas.NowTimestamp()},
		game:   game,
	}
	lossSess := &Session{Store: lossStore}
	for i := 1; i <= 4; i++ {
		gs, err = lossSess.SubmitTurn(ctx, schemas.ConnectionTurnSubmission{
			PlayerID: "p2",
			GameID:   "game-1",
			Entries:  []string{"A1", "B1", "C1", fmt.Sprintf("D%d", i)},
		})
		if err != nil {
			t.Fatal(err)
		}
	}
	if !gs.Lost || gs.Won || lossStore.player.GamesLost != 1 || lossStore.player.FourMistakes != 1 {
		t.Fatalf("unexpected loss state: gs=%+v player=%+v", gs, lossStore.player)
	}
}

func TestLoadFromDBDoesNotSwallowDatabaseErrors(t *testing.T) {
	store := &memStore{
		player:   &schemas.Player{PlayerID: "p1", Timestamp: schemas.NowTimestamp()},
		game:     sampleGame(),
		stateErr: schemas.ErrDatabase,
	}
	sess := &Session{Store: store}
	_, _, _, err := sess.LoadFromDB(context.Background(), schemas.GameStateID{PlayerID: "p1", GameID: "game-1"})
	if !errors.Is(err, schemas.ErrDatabase) {
		t.Fatalf("expected ErrDatabase to propagate, got %v", err)
	}
}

func TestWinMapNonNilAndCorruptDimensionGuards(t *testing.T) {
	ctx := context.Background()
	store := &memStore{
		player: &schemas.Player{PlayerID: "p1", Timestamp: schemas.NowTimestamp()},
		game:   sampleGame(),
	}
	sess := &Session{Store: store}
	var gs *schemas.GameState
	var err error
	for _, grp := range [][]string{
		{"A1", "A2", "A3", "A4"},
		{"B1", "B2", "B3", "B4"},
		{"C1", "C2", "C3", "C4"},
		{"D1", "D2", "D3", "D4"},
	} {
		gs, err = sess.SubmitTurn(ctx, schemas.ConnectionTurnSubmission{PlayerID: "p1", GameID: "game-1", Entries: grp})
		if err != nil {
			t.Fatal(err)
		}
	}
	rem, ok := gs.ToMap()["remaining_entries"].([]string)
	if !ok || rem == nil || len(rem) != 0 {
		t.Fatalf("expected non-nil empty remaining_entries after win, got %#v", gs.ToMap()["remaining_entries"])
	}

	negGame := sampleGame()
	negGame.NConnections = -1
	negGame.NEntries = 4
	if initGS := BuildInitialGameState("p1", negGame); initGS == nil {
		t.Fatal("BuildInitialGameState returned nil")
	}
	if tc, fc := CheckMatch(negGame, schemas.ConnectionTurnSubmission{Entries: []string{}}); tc != nil || fc == nil || fc.Entries == nil {
		t.Fatalf("unexpected CheckMatch result for negative dims: tc=%+v fc=%+v", tc, fc)
	}

	zeroGame := sampleGame()
	zeroGame.NEntries = 0
	if tc, fc := CheckMatch(zeroGame, schemas.ConnectionTurnSubmission{Entries: []string{}}); tc != nil || fc == nil || fc.OneAway {
		t.Fatalf("expected non-match for n_entries=0, got tc=%+v fc=%+v", tc, fc)
	}

	oneGame := sampleGame()
	oneGame.NEntries = 1
	if tc, fc := CheckMatch(oneGame, schemas.ConnectionTurnSubmission{Entries: []string{"UNKNOWN"}}); tc != nil || fc == nil || fc.OneAway {
		t.Fatalf("expected one_away=false for n_entries=1 unknown entry, got tc=%+v fc=%+v", tc, fc)
	}
}
