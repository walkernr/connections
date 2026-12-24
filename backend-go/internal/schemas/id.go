package schemas

import (
	"fmt"
	"regexp"
	"strings"
)

var (
	gameIDRe         = regexp.MustCompile(`^[A-Za-z0-9._-]{1,128}$`)
	reservedDocRe    = regexp.MustCompile(`^__.*__$`)
	controlOrSpaceRe = regexp.MustCompile(`[\x00-\x20\x7f]`)
)

func validateDocIDCommon(value, label string, maxLength int) (string, error) {
	cleaned := strings.TrimFunc(value, IsPythonSpace)
	n := len([]rune(cleaned))
	if n == 0 || n > maxLength {
		return "", fmt.Errorf("%s must be between 1 and %d characters", label, maxLength)
	}
	if cleaned == "." || cleaned == ".." || reservedDocRe.MatchString(cleaned) {
		return "", fmt.Errorf("%s uses a reserved document identifier", label)
	}
	if strings.ContainsAny(cleaned, `/\`) || controlOrSpaceRe.MatchString(cleaned) {
		return "", fmt.Errorf("%s contains disallowed characters", label)
	}
	return cleaned, nil
}

// ValidatePlayerID trims and checks a player Firestore document identifier.
func ValidatePlayerID(value string) (string, error) {
	return validateDocIDCommon(value, "player_id", 254)
}

// ValidateGameID trims and checks a game Firestore document identifier.
func ValidateGameID(value string) (string, error) {
	cleaned, err := validateDocIDCommon(value, "game_id", 128)
	if err != nil {
		return "", err
	}
	if !gameIDRe.MatchString(cleaned) {
		return "", fmt.Errorf("game_id may only contain ASCII letters, digits, '.', '_', and '-'")
	}
	return cleaned, nil
}

// PlayerID identifies a player.
type PlayerID struct {
	PlayerID string `json:"player_id" firestore:"player_id"`
}

// GameID identifies a game.
type GameID struct {
	GameID string `json:"game_id" firestore:"game_id"`
}

// GameStateID identifies a player's state for a specific game.
type GameStateID struct {
	GameID   string `json:"game_id" firestore:"game_id"`
	PlayerID string `json:"player_id" firestore:"player_id"`
}
