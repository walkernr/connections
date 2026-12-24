package session

import (
	"context"
	"crypto/rand"
	"encoding/binary"
	"errors"
	"fmt"
	"log/slog"
	"strconv"

	"cloud.google.com/go/firestore"
	"github.com/walkernr/connections/backend-go/internal/schemas"
	"github.com/walkernr/connections/backend-go/internal/settings"
)

// Store abstracts Firestore reads and transactional writes for Session.
type Store interface {
	LoadPlayer(ctx context.Context, playerID string) (*schemas.Player, error)
	LoadGame(ctx context.Context, gameID string) (*schemas.Game, error)
	LoadGameState(ctx context.Context, playerID, gameID string) (*schemas.GameState, error)
	CreateGameState(ctx context.Context, gs *schemas.GameState) error
	RunTurnTransaction(
		ctx context.Context,
		playerID, gameID string,
		fn func(player *schemas.Player, existing *schemas.GameState) (updatedPlayer *schemas.Player, updatedState *schemas.GameState, turnToSave *schemas.ConnectionTurn, changed bool, err error),
	) (*schemas.GameState, error)
}

// FirestoreStore implements Store backed by Google Cloud Firestore.
type FirestoreStore struct {
	Client  *firestore.Client
	Limiter schemas.Limiter
	Cfg     *settings.Settings
}

func (s *FirestoreStore) LoadPlayer(ctx context.Context, playerID string) (*schemas.Player, error) {
	return schemas.LoadPlayerFromDB(ctx, s.Client, s.Limiter, playerID)
}

func (s *FirestoreStore) LoadGame(ctx context.Context, gameID string) (*schemas.Game, error) {
	return schemas.LoadGameFromDB(ctx, s.Client, s.Limiter, s.Cfg, gameID)
}

func (s *FirestoreStore) LoadGameState(ctx context.Context, playerID, gameID string) (*schemas.GameState, error) {
	return schemas.LoadGameStateFromDB(ctx, s.Client, s.Limiter, s.Cfg, playerID, gameID)
}

func (s *FirestoreStore) CreateGameState(ctx context.Context, gs *schemas.GameState) error {
	return schemas.CreateGameStateInDB(ctx, s.Client, s.Limiter, gs)
}

func (s *FirestoreStore) RunTurnTransaction(
	ctx context.Context,
	playerID, gameID string,
	fn func(player *schemas.Player, existing *schemas.GameState) (*schemas.Player, *schemas.GameState, *schemas.ConnectionTurn, bool, error),
) (*schemas.GameState, error) {
	if err := schemas.WaitLimiter(ctx, s.Limiter); err != nil {
		return nil, fmt.Errorf("%w: %v", schemas.ErrDatabase, err)
	}
	playerRef := s.Client.Collection("players").Doc(playerID)
	stateRef := playerRef.Collection("games").Doc(gameID)

	var result *schemas.GameState
	err := s.Client.RunTransaction(ctx, func(txCtx context.Context, tx *firestore.Transaction) error {
		playerSnap, err := tx.Get(playerRef)
		if err != nil {
			if errors.Is(schemas.MapFirestoreErr(err), schemas.ErrDocumentNotFound) {
				return fmt.Errorf("%w: player record does not exist", schemas.ErrDocumentNotFound)
			}
			return err
		}
		if !playerSnap.Exists() {
			return fmt.Errorf("%w: player record does not exist", schemas.ErrDocumentNotFound)
		}
		player, err := schemas.PlayerFromMap(playerSnap.Data())
		if err != nil {
			return fmt.Errorf("%w: %v", schemas.ErrDocumentValidation, err)
		}

		var existing *schemas.GameState
		stateSnap, err := tx.Get(stateRef)
		if err != nil {
			if !errors.Is(schemas.MapFirestoreErr(err), schemas.ErrDocumentNotFound) {
				return err
			}
		} else if stateSnap.Exists() {
			gs, err := schemas.GameStateFromMap(stateSnap.Data(), s.Cfg)
			if err != nil {
				return fmt.Errorf("%w: %v", schemas.ErrDocumentValidation, err)
			}
			existing = gs
		}

		updatedPlayer, updatedState, turnToSave, changed, err := fn(player, existing)
		if err != nil {
			return err
		}
		result = updatedState
		if !changed {
			return nil
		}

		if turnToSave != nil {
			turnRef := stateRef.Collection("turns").Doc(strconv.Itoa(turnToSave.TurnNumber))
			if err := tx.Set(turnRef, turnToSave.ToMap(), firestore.MergeAll); err != nil {
				return err
			}
		}
		if err := tx.Set(stateRef, updatedState.ToMap(), firestore.MergeAll); err != nil {
			return err
		}
		if err := tx.Set(playerRef, updatedPlayer.ToMap(), firestore.MergeAll); err != nil {
			return err
		}
		return nil
	})
	if err != nil {
		if errors.Is(err, schemas.ErrDocumentNotFound) || errors.Is(err, schemas.ErrDocumentValidation) {
			return nil, err
		}
		slog.Error("Transactional turn submission failed", "error", err)
		return nil, fmt.Errorf("%w: failed to submit turn", schemas.ErrDatabase)
	}
	return result, nil
}

// Session implements Connections gameplay rules and atomic persistence.
type Session struct {
	Store Store
}

func cryptoShuffle(items []string) {
	for i := len(items) - 1; i > 0; i-- {
		var buf [8]byte
		if _, err := rand.Read(buf[:]); err != nil {
			continue
		}
		j := int(binary.BigEndian.Uint64(buf[:]) % uint64(i+1))
		items[i], items[j] = items[j], items[i]
	}
}

// BuildInitialGameState constructs a shuffled initial GameState for a player and game.
func BuildInitialGameState(playerID string, game *schemas.Game) *schemas.GameState {
	entries := make([]string, 0, max(0, game.NConnections*game.NEntries))
	for _, conn := range game.TrueConnections {
		entries = append(entries, conn.Entries...)
	}
	cryptoShuffle(entries)
	gen := game.GameGeneration
	gen.PlayerID = playerID
	gen.Timestamp = schemas.NowTimestamp()
	return &schemas.GameState{
		GameGeneration:   gen,
		TrueConnections:  []schemas.TrueConnection{},
		FalseConnections: []schemas.FalseConnection{},
		Won:              false,
		Lost:             false,
		Mistakes:         0,
		RemainingEntries: entries,
		TurnCount:        0,
		GuessHistory:     [][]string{},
	}
}

// IsInvalidOrRepeat reports whether a turn failed validation or duplicated a prior wrong guess.
func IsInvalidOrRepeat(turn *schemas.ConnectionTurn) bool {
	return turn.Repeat || turn.InvalidLength || turn.InvalidEntry || turn.InvalidUniqueness
}

// StartGame returns an existing GameState or atomically creates a new one.
func (s *Session) StartGame(ctx context.Context, player *schemas.Player, game *schemas.Game) (*schemas.GameState, error) {
	gs, err := s.Store.LoadGameState(ctx, player.PlayerID, game.GameID)
	if err == nil {
		return gs, nil
	}
	if !errors.Is(err, schemas.ErrDocumentNotFound) {
		return nil, err
	}
	initial := BuildInitialGameState(player.PlayerID, game)
	if err := s.Store.CreateGameState(ctx, initial); err != nil {
		if errors.Is(err, schemas.ErrAlreadyExists) {
			return s.Store.LoadGameState(ctx, player.PlayerID, game.GameID)
		}
		return nil, err
	}
	return initial, nil
}

// LoadFromDB loads Player, Game, and optional GameState (swallowing only ErrDocumentNotFound for GameState).
func (s *Session) LoadFromDB(ctx context.Context, id schemas.GameStateID) (*schemas.Player, *schemas.Game, *schemas.GameState, error) {
	player, err := s.Store.LoadPlayer(ctx, id.PlayerID)
	if err != nil {
		return nil, nil, nil, err
	}
	game, err := s.Store.LoadGame(ctx, id.GameID)
	if err != nil {
		return nil, nil, nil, err
	}
	gs, err := s.Store.LoadGameState(ctx, id.PlayerID, id.GameID)
	if err != nil {
		if errors.Is(err, schemas.ErrDocumentNotFound) {
			return player, game, nil, nil
		}
		return nil, nil, nil, err
	}
	return player, game, gs, nil
}

// LoadOrStartGame fetches a player's state for a game or creates it atomically on first play.
func (s *Session) LoadOrStartGame(ctx context.Context, id schemas.GameStateID) (*schemas.GameState, error) {
	player, game, gs, err := s.LoadFromDB(ctx, id)
	if err != nil {
		return nil, err
	}
	if gs != nil {
		return gs, nil
	}
	initial := BuildInitialGameState(player.PlayerID, game)
	if err := s.Store.CreateGameState(ctx, initial); err != nil {
		if errors.Is(err, schemas.ErrAlreadyExists) {
			return s.Store.LoadGameState(ctx, player.PlayerID, game.GameID)
		}
		return nil, err
	}
	return initial, nil
}

type targetKey struct {
	difficulty  schemas.Difficulty
	description string
	hasExp      bool
	explanation string
}

// CheckInvalidEntry reports whether any submitted entry is absent from remaining_entries.
func CheckInvalidEntry(gs *schemas.GameState, sub schemas.ConnectionTurnSubmission) bool {
	remaining := make(map[string]struct{}, len(gs.RemainingEntries))
	for _, e := range gs.RemainingEntries {
		remaining[e] = struct{}{}
	}
	for _, e := range sub.Entries {
		if _, ok := remaining[e]; !ok {
			return true
		}
	}
	return false
}

// CheckInvalidLength reports whether the submission count differs from game.NEntries.
func CheckInvalidLength(game *schemas.Game, sub schemas.ConnectionTurnSubmission) bool {
	return len(sub.Entries) != game.NEntries
}

// CheckInvalidUniqueness reports whether the submission contains duplicate entries.
func CheckInvalidUniqueness(sub schemas.ConnectionTurnSubmission) bool {
	seen := make(map[string]struct{}, len(sub.Entries))
	for _, e := range sub.Entries {
		if _, dup := seen[e]; dup {
			return true
		}
		seen[e] = struct{}{}
	}
	return false
}

// CheckRepeat reports whether the submission set matches any prior false connection.
func CheckRepeat(gs *schemas.GameState, sub schemas.ConnectionTurnSubmission) bool {
	submitted := make(map[string]struct{}, len(sub.Entries))
	for _, e := range sub.Entries {
		submitted[e] = struct{}{}
	}
	for _, fc := range gs.FalseConnections {
		prior := make(map[string]struct{}, len(fc.Entries))
		for _, e := range fc.Entries {
			prior[e] = struct{}{}
		}
		if len(prior) != len(submitted) {
			continue
		}
		same := true
		for e := range submitted {
			if _, ok := prior[e]; !ok {
				same = false
				break
			}
		}
		if same {
			return true
		}
	}
	return false
}

// CheckMatch evaluates a submission against the puzzle's true connections.
func CheckMatch(game *schemas.Game, sub schemas.ConnectionTurnSubmission) (*schemas.TrueConnection, *schemas.FalseConnection) {
	entries := sub.Entries
	unique := make([]string, 0, len(entries))
	seen := make(map[string]struct{}, len(entries))
	for _, e := range entries {
		if _, ok := seen[e]; !ok {
			seen[e] = struct{}{}
			unique = append(unique, e)
		}
	}
	if len(entries) != game.NEntries || len(unique) != game.NEntries {
		return nil, &schemas.FalseConnection{Entries: schemas.CloneStrings(entries), OneAway: false}
	}

	entryToTarget := make(map[string]targetKey, max(0, game.NConnections*game.NEntries))
	for _, tc := range game.TrueConnections {
		key := targetKey{difficulty: tc.Difficulty, description: tc.Description}
		if tc.Explanation != nil {
			key.hasExp = true
			key.explanation = *tc.Explanation
		}
		for _, e := range tc.Entries {
			entryToTarget[e] = key
		}
	}

	counts := make(map[targetKey]int)
	var bestKey targetKey
	bestScore := 0
	for _, e := range unique {
		target, ok := entryToTarget[e]
		if !ok {
			continue
		}
		counts[target]++
		if counts[target] > bestScore {
			bestScore = counts[target]
			bestKey = target
		}
	}
	if len(counts) == 0 {
		return nil, &schemas.FalseConnection{Entries: schemas.CloneStrings(entries), OneAway: false}
	}
	if bestScore == game.NEntries {
		var exp *string
		if bestKey.hasExp {
			val := bestKey.explanation
			exp = &val
		}
		return &schemas.TrueConnection{
			Entries:     schemas.CloneStrings(entries),
			Difficulty:  bestKey.difficulty,
			Description: bestKey.description,
			Explanation: exp,
		}, nil
	}
	if bestScore == game.NEntries-1 {
		return nil, &schemas.FalseConnection{Entries: schemas.CloneStrings(entries), OneAway: true}
	}
	return nil, &schemas.FalseConnection{Entries: schemas.CloneStrings(entries), OneAway: false}
}

// BuildEvaluatedTurn evaluates a submission without mutating state, short-circuiting invalid/repeat turns.
func BuildEvaluatedTurn(game *schemas.Game, gs *schemas.GameState, sub schemas.ConnectionTurnSubmission) *schemas.ConnectionTurn {
	invalidLength := CheckInvalidLength(game, sub)
	invalidEntry := CheckInvalidEntry(gs, sub)
	invalidUniqueness := CheckInvalidUniqueness(sub)
	repeat := CheckRepeat(gs, sub)

	match := false
	var diff *schemas.Difficulty
	var desc *string
	var exp *string
	oneAway := false

	if !(invalidLength || invalidEntry || invalidUniqueness || repeat) {
		tc, fc := CheckMatch(game, sub)
		if tc != nil {
			match = true
			d := tc.Difficulty
			s := tc.Description
			diff = &d
			desc = &s
			exp = tc.Explanation
		} else if fc != nil {
			oneAway = fc.OneAway
		}
	}

	return &schemas.ConnectionTurn{
		PlayerID:          gs.PlayerID,
		GameID:            gs.GameID,
		Entries:           schemas.CloneStrings(sub.Entries),
		Timestamp:         schemas.NowTimestamp(),
		TurnNumber:        gs.TurnCount,
		Match:             match,
		Difficulty:        diff,
		Description:       desc,
		Explanation:       exp,
		OneAway:           oneAway,
		Repeat:            repeat,
		InvalidLength:     invalidLength,
		InvalidEntry:      invalidEntry,
		InvalidUniqueness: invalidUniqueness,
	}
}

// ApplyTurnToGameState updates GameState for a valid, non-repeat evaluated turn.
func ApplyTurnToGameState(gs *schemas.GameState, turn *schemas.ConnectionTurn) {
	if IsInvalidOrRepeat(turn) {
		return
	}
	gs.EnsureSlices()
	gs.TurnCount++
	if turn.Match && turn.Difficulty != nil && turn.Description != nil {
		gs.GuessHistory = append(gs.GuessHistory, schemas.CloneStrings(turn.Entries))
		gs.TrueConnections = append(gs.TrueConnections, schemas.TrueConnection{
			Entries:     schemas.CloneStrings(turn.Entries),
			Difficulty:  *turn.Difficulty,
			Description: *turn.Description,
			Explanation: turn.Explanation,
		})
		matched := make(map[string]struct{}, len(turn.Entries))
		for _, e := range turn.Entries {
			matched[e] = struct{}{}
		}
		nextRemaining := make([]string, 0, len(gs.RemainingEntries))
		for _, e := range gs.RemainingEntries {
			if _, ok := matched[e]; !ok {
				nextRemaining = append(nextRemaining, e)
			}
		}
		gs.RemainingEntries = nextRemaining
		if len(gs.RemainingEntries) == 0 {
			gs.Won = true
		}
	} else {
		gs.GuessHistory = append(gs.GuessHistory, schemas.CloneStrings(turn.Entries))
		gs.Mistakes++
		gs.FalseConnections = append(gs.FalseConnections, schemas.FalseConnection{
			Entries: schemas.CloneStrings(turn.Entries),
			OneAway: turn.OneAway,
		})
		if gs.Mistakes >= gs.MaxMistakes {
			gs.Lost = true
		}
	}
}

// ApplyTurnToPlayer updates Player counters for an evaluated turn.
func ApplyTurnToPlayer(player *schemas.Player, gs *schemas.GameState, turn *schemas.ConnectionTurn) {
	player.Submissions++
	if turn.Match && !IsInvalidOrRepeat(turn) {
		player.CorrectSubmissions++
		if len(gs.TrueConnections) == 1 && turn.Difficulty != nil {
			switch *turn.Difficulty {
			case schemas.DifficultyTricky:
				player.TrickyFirst++
			case schemas.DifficultySubtle:
				player.SubtleFirst++
			case schemas.DifficultyChallenging:
				player.ChallengingFirst++
			case schemas.DifficultyStraightforward:
				player.StraightforwardFirst++
			}
		}
		return
	}
	switch {
	case turn.InvalidLength || turn.InvalidEntry || turn.InvalidUniqueness:
		player.InvalidSubmissions++
	case turn.Repeat:
		player.RepeatSubmissions++
	case turn.OneAway:
		player.OneAwaySubmissions++
	default:
		player.IncorrectSubmissions++
	}
}

// ApplyGameEndToPlayer updates Player win/loss/mistake-bucket counters when a game finishes.
func ApplyGameEndToPlayer(player *schemas.Player, gs *schemas.GameState) {
	if gs.Won {
		player.GamesPlayed++
		player.GamesWon++
		switch gs.Mistakes {
		case 0:
			player.ZeroMistakes++
		case 1:
			player.OneMistake++
		case 2:
			player.TwoMistakes++
		case 3:
			player.ThreeMistakes++
		}
	} else if gs.Lost {
		player.GamesPlayed++
		player.GamesLost++
		if gs.Mistakes >= 4 {
			player.FourMistakes++
		}
	}
}

// SubmitTurn evaluates and persists a turn atomically inside a transaction.
func (s *Session) SubmitTurn(ctx context.Context, sub schemas.ConnectionTurnSubmission) (*schemas.GameState, error) {
	game, err := s.Store.LoadGame(ctx, sub.GameID)
	if err != nil {
		return nil, err
	}
	return s.Store.RunTurnTransaction(ctx, sub.PlayerID, sub.GameID, func(player *schemas.Player, existing *schemas.GameState) (*schemas.Player, *schemas.GameState, *schemas.ConnectionTurn, bool, error) {
		gs := existing
		if gs == nil {
			gs = BuildInitialGameState(player.PlayerID, game)
		}
		if gs.Won || gs.Lost {
			slog.Info("Ignoring turn submission for completed game", "game_id", schemas.SafeLogValue(gs.GameID))
			return player, gs, nil, false, nil
		}
		turn := BuildEvaluatedTurn(game, gs, sub)
		ApplyTurnToGameState(gs, turn)
		ApplyTurnToPlayer(player, gs, turn)
		ApplyGameEndToPlayer(player, gs)

		var turnToSave *schemas.ConnectionTurn
		if !IsInvalidOrRepeat(turn) {
			turnToSave = turn
		}
		return player, gs, turnToSave, true, nil
	})
}
