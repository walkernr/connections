package schemas

import "strings"

// MaskCreatorID strips an email domain so cross-user responses expose only a non-PII handle.
func MaskCreatorID(playerID string) string {
	cleaned := strings.TrimSpace(playerID)
	if before, _, ok := strings.Cut(cleaned, "@"); ok {
		local := strings.TrimSpace(before)
		if local != "" {
			return local
		}
		return "player"
	}
	if cleaned == "" {
		return "player"
	}
	return cleaned
}

// GameProgress summarizes the caller's status on a browsable puzzle.
type GameProgress struct {
	Started          bool `json:"started"`
	Completed        bool `json:"completed"`
	Won              bool `json:"won"`
	Lost             bool `json:"lost"`
	Mistakes         int  `json:"mistakes"`
	ConnectionsFound int  `json:"connections_found"`
	Turns            int  `json:"turns"`
}

// GameProgressFromState derives GameProgress from an optional GameState.
func GameProgressFromState(gs *GameState) GameProgress {
	if gs == nil {
		return GameProgress{}
	}
	return GameProgress{
		Started:          true,
		Completed:        gs.Won || gs.Lost,
		Won:              gs.Won,
		Lost:             gs.Lost,
		Mistakes:         gs.Mistakes,
		ConnectionsFound: len(gs.TrueConnections),
		Turns:            gs.TurnCount,
	}
}

// BrowsableGame pairs public puzzle metadata (with masked creator) and player progress.
type BrowsableGame struct {
	GameGeneration
	Progress GameProgress `json:"progress"`
}

// BrowsableGameFromState constructs a BrowsableGame from a Game and optional GameState.
func BrowsableGameFromState(game *Game, gs *GameState) BrowsableGame {
	gen := game.GameGeneration
	gen.PlayerID = MaskCreatorID(gen.PlayerID)
	return BrowsableGame{
		GameGeneration: gen,
		Progress:       GameProgressFromState(gs),
	}
}

// BrowsableGames is the paginated response returned by GET /api/game/browse.
type BrowsableGames struct {
	Games      []BrowsableGame `json:"games"`
	NextCursor *string         `json:"next_cursor"`
	HasMore    bool            `json:"has_more"`
}
