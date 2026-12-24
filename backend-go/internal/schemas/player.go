package schemas

import (
	"context"
	"errors"
	"fmt"

	"cloud.google.com/go/firestore"
)

// Player holds cumulative lifetime statistics for a Connections player.
type Player struct {
	PlayerID             string `json:"player_id"`
	Timestamp            string `json:"timestamp"`
	GamesCreated         int    `json:"games_created"`
	GamesPlayed          int    `json:"games_played"`
	GamesWon             int    `json:"games_won"`
	GamesLost            int    `json:"games_lost"`
	TrickyFirst          int    `json:"tricky_first"`
	SubtleFirst          int    `json:"subtle_first"`
	ChallengingFirst     int    `json:"challenging_first"`
	StraightforwardFirst int    `json:"straightforward_first"`
	ZeroMistakes         int    `json:"zero_mistakes"`
	OneMistake           int    `json:"one_mistake"`
	TwoMistakes          int    `json:"two_mistakes"`
	ThreeMistakes        int    `json:"three_mistakes"`
	FourMistakes         int    `json:"four_mistakes"`
	Submissions          int    `json:"submissions"`
	CorrectSubmissions   int    `json:"correct_submissions"`
	RepeatSubmissions    int    `json:"repeat_submissions"`
	OneAwaySubmissions   int    `json:"one_away_submissions"`
	InvalidSubmissions   int    `json:"invalid_submissions"`
	IncorrectSubmissions int    `json:"incorrect_submissions"`
}

// NewPlayer creates a zero-initialized Player with a current UTC timestamp.
func NewPlayer(playerID string) (*Player, error) {
	cleaned, err := ValidatePlayerID(playerID)
	if err != nil {
		return nil, err
	}
	return &Player{
		PlayerID:  cleaned,
		Timestamp: NowTimestamp(),
	}, nil
}

// PlayerFromMap validates and parses a Player from Firestore or JSON data.
func PlayerFromMap(m map[string]any) (*Player, error) {
	if m == nil {
		return nil, fmt.Errorf("player document is empty")
	}
	rawID, ok := m["player_id"].(string)
	if !ok {
		return nil, fmt.Errorf("missing player_id")
	}
	pid, err := ValidatePlayerID(rawID)
	if err != nil {
		return nil, err
	}
	ts := NowTimestamp()
	if rawTS, exists := m["timestamp"]; exists {
		var err error
		ts, err = NormalizeTimestampValue(rawTS)
		if err != nil {
			return nil, fmt.Errorf("timestamp: %w", err)
		}
	}
	p := &Player{PlayerID: pid, Timestamp: ts}
	fields := []struct {
		key string
		dst *int
	}{
		{"games_created", &p.GamesCreated},
		{"games_played", &p.GamesPlayed},
		{"games_won", &p.GamesWon},
		{"games_lost", &p.GamesLost},
		{"tricky_first", &p.TrickyFirst},
		{"subtle_first", &p.SubtleFirst},
		{"challenging_first", &p.ChallengingFirst},
		{"straightforward_first", &p.StraightforwardFirst},
		{"zero_mistakes", &p.ZeroMistakes},
		{"one_mistake", &p.OneMistake},
		{"two_mistakes", &p.TwoMistakes},
		{"three_mistakes", &p.ThreeMistakes},
		{"four_mistakes", &p.FourMistakes},
		{"submissions", &p.Submissions},
		{"correct_submissions", &p.CorrectSubmissions},
		{"repeat_submissions", &p.RepeatSubmissions},
		{"one_away_submissions", &p.OneAwaySubmissions},
		{"invalid_submissions", &p.InvalidSubmissions},
		{"incorrect_submissions", &p.IncorrectSubmissions},
	}
	for _, f := range fields {
		val, err := toNonNegIntDefault(m, f.key, 0)
		if err != nil {
			return nil, err
		}
		*f.dst = val
	}
	return p, nil
}

// ToMap converts Player to a Firestore-compatible map.
func (p *Player) ToMap() map[string]any {
	ts := p.Timestamp
	if ts == "" {
		ts = NowTimestamp()
	} else if parsed, err := ParseTimestamp(ts); err == nil {
		ts = FormatTimestamp(parsed)
	}
	return map[string]any{
		"player_id":             p.PlayerID,
		"timestamp":             ts,
		"games_created":         p.GamesCreated,
		"games_played":          p.GamesPlayed,
		"games_won":             p.GamesWon,
		"games_lost":            p.GamesLost,
		"tricky_first":          p.TrickyFirst,
		"subtle_first":          p.SubtleFirst,
		"challenging_first":     p.ChallengingFirst,
		"straightforward_first": p.StraightforwardFirst,
		"zero_mistakes":         p.ZeroMistakes,
		"one_mistake":           p.OneMistake,
		"two_mistakes":          p.TwoMistakes,
		"three_mistakes":        p.ThreeMistakes,
		"four_mistakes":         p.FourMistakes,
		"submissions":           p.Submissions,
		"correct_submissions":   p.CorrectSubmissions,
		"repeat_submissions":    p.RepeatSubmissions,
		"one_away_submissions":  p.OneAwaySubmissions,
		"invalid_submissions":   p.InvalidSubmissions,
		"incorrect_submissions": p.IncorrectSubmissions,
	}
}

// LoadPlayerFromDB reads players/{playerID}.
func LoadPlayerFromDB(ctx context.Context, client *firestore.Client, limiter Limiter, playerID string) (*Player, error) {
	if err := WaitLimiter(ctx, limiter); err != nil {
		return nil, fmt.Errorf("%w: %v", ErrDatabase, err)
	}
	snap, err := client.Collection("players").Doc(playerID).Get(ctx)
	if err != nil {
		if errors.Is(MapFirestoreErr(err), ErrDocumentNotFound) {
			return nil, fmt.Errorf("%w: player record does not exist", ErrDocumentNotFound)
		}
		return nil, fmt.Errorf("%w: failed to read player: %v", ErrDatabase, err)
	}
	if !snap.Exists() {
		return nil, fmt.Errorf("%w: player record does not exist", ErrDocumentNotFound)
	}
	p, err := PlayerFromMap(snap.Data())
	if err != nil {
		return nil, fmt.Errorf("%w: %v", ErrDocumentValidation, err)
	}
	return p, nil
}

// CreatePlayerInDB atomically creates players/{playerID}.
func CreatePlayerInDB(ctx context.Context, client *firestore.Client, limiter Limiter, player *Player) error {
	if err := WaitLimiter(ctx, limiter); err != nil {
		return fmt.Errorf("%w: %v", ErrDatabase, err)
	}
	_, err := client.Collection("players").Doc(player.PlayerID).Create(ctx, player.ToMap())
	if err != nil {
		if errors.Is(MapFirestoreErr(err), ErrAlreadyExists) {
			return ErrAlreadyExists
		}
		return fmt.Errorf("%w: failed to create player: %v", ErrDatabase, err)
	}
	return nil
}
