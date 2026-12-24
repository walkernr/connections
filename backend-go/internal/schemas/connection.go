package schemas

import (
	"fmt"
	"strings"
)

// Difficulty represents a Connections category difficulty tier.
type Difficulty string

const (
	DifficultyStraightforward Difficulty = "STRAIGHTFORWARD"
	DifficultyChallenging     Difficulty = "CHALLENGING"
	DifficultySubtle          Difficulty = "SUBTLE"
	DifficultyTricky          Difficulty = "TRICKY"
)

// AllDifficulties lists all 4 canonical difficulty values in order.
var AllDifficulties = []Difficulty{
	DifficultyStraightforward,
	DifficultyChallenging,
	DifficultySubtle,
	DifficultyTricky,
}

// ExampleDifficultyMap maps NYT archive numeric difficulty levels to Difficulty strings.
var ExampleDifficultyMap = map[int]Difficulty{
	0: DifficultyStraightforward,
	1: DifficultyChallenging,
	2: DifficultySubtle,
	3: DifficultyTricky,
}

// ParseDifficulty normalizes and validates a difficulty string.
func ParseDifficulty(raw string) (Difficulty, error) {
	cleaned := strings.ToUpper(strings.TrimSpace(raw))
	switch Difficulty(cleaned) {
	case DifficultyStraightforward, DifficultyChallenging, DifficultySubtle, DifficultyTricky:
		return Difficulty(cleaned), nil
	default:
		return "", fmt.Errorf("invalid difficulty %q", raw)
	}
}

// TrueConnection is a valid category group in a Connections puzzle.
type TrueConnection struct {
	Entries     []string   `json:"entries"`
	Difficulty  Difficulty `json:"difficulty"`
	Description string     `json:"description"`
	Explanation *string    `json:"explanation"`
}

// ToMap returns a Firestore-compatible map matching Python's model_dump(mode="json").
func (c TrueConnection) ToMap() map[string]any {
	entries := c.Entries
	if entries == nil {
		entries = []string{}
	}
	var explanation any
	if c.Explanation != nil {
		explanation = *c.Explanation
	}
	return map[string]any{
		"entries":     CloneStrings(entries),
		"difficulty":  string(c.Difficulty),
		"description": c.Description,
		"explanation": explanation,
	}
}

// TrueConnectionFromMap parses a TrueConnection from a decoded JSON/Firestore map.
func TrueConnectionFromMap(m map[string]any) (TrueConnection, error) {
	if m == nil {
		return TrueConnection{}, fmt.Errorf("connection must be an object")
	}
	rawDiff, ok := m["difficulty"].(string)
	if !ok {
		return TrueConnection{}, fmt.Errorf("connection missing string difficulty")
	}
	diff, err := ParseDifficulty(rawDiff)
	if err != nil {
		return TrueConnection{}, err
	}
	desc, ok := m["description"].(string)
	if !ok {
		return TrueConnection{}, fmt.Errorf("connection missing string description")
	}
	var explanation *string
	if rawExp, exists := m["explanation"]; exists && rawExp != nil {
		expStr, ok := rawExp.(string)
		if !ok {
			return TrueConnection{}, fmt.Errorf("connection explanation must be a string")
		}
		explanation = &expStr
	}
	entries, err := toStringSlice(m["entries"], false)
	if err != nil {
		return TrueConnection{}, fmt.Errorf("connection entries: %w", err)
	}
	return TrueConnection{
		Entries:     entries,
		Difficulty:  diff,
		Description: desc,
		Explanation: explanation,
	}, nil
}

// TrueConnectionFromNYT parses a single Eyefyre NYT archive answer entry.
func TrueConnectionFromNYT(m map[string]any) (TrueConnection, error) {
	if m == nil {
		return TrueConnection{}, fmt.Errorf("NYT connection must be an object")
	}
	level, ok := toStrictInt(m["level"])
	if !ok {
		return TrueConnection{}, fmt.Errorf("unsupported NYT difficulty level: %v", m["level"])
	}
	diff, exists := ExampleDifficultyMap[level]
	if !exists {
		return TrueConnection{}, fmt.Errorf("unsupported NYT difficulty level: %d", level)
	}
	group, ok := m["group"].(string)
	if !ok || strings.TrimSpace(group) == "" {
		return TrueConnection{}, fmt.Errorf("NYT connection missing valid group description")
	}
	rawMembers, err := toStringSlice(m["members"], false)
	if err != nil || len(rawMembers) == 0 {
		return TrueConnection{}, fmt.Errorf("NYT connection missing valid members list")
	}
	cleaned := make([]string, 0, len(rawMembers))
	for _, s := range rawMembers {
		trimmed := strings.TrimSpace(s)
		if trimmed == "" {
			return TrueConnection{}, fmt.Errorf("NYT connection contains empty or non-string entries")
		}
		cleaned = append(cleaned, trimmed)
	}
	return TrueConnection{
		Difficulty:  diff,
		Description: strings.TrimSpace(group),
		Entries:     cleaned,
	}, nil
}

// FalseConnection is an incorrect submitted group.
type FalseConnection struct {
	Entries []string `json:"entries"`
	OneAway bool     `json:"one_away"`
}

// ToMap returns a Firestore-compatible map matching Python's model_dump(mode="json").
func (c FalseConnection) ToMap() map[string]any {
	entries := c.Entries
	if entries == nil {
		entries = []string{}
	}
	return map[string]any{
		"entries":  CloneStrings(entries),
		"one_away": c.OneAway,
	}
}

// FalseConnectionFromMap parses a FalseConnection from a decoded map.
func FalseConnectionFromMap(m map[string]any) (FalseConnection, error) {
	if m == nil {
		return FalseConnection{}, fmt.Errorf("false connection must be an object")
	}
	entries, err := toStringSlice(m["entries"], false)
	if err != nil {
		return FalseConnection{}, fmt.Errorf("false connection entries: %w", err)
	}
	oneAway, err := toBoolDefault(m, "one_away", false)
	if err != nil {
		return FalseConnection{}, err
	}
	return FalseConnection{
		Entries: entries,
		OneAway: oneAway,
	}, nil
}
