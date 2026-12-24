package schemas

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"math"
	"regexp"
	"strings"
	"unicode"
)

// Limiter is satisfied by *golang.org/x/time/rate.Limiter and waitable test stubs.
type Limiter interface {
	Wait(ctx context.Context) error
}

// WaitLimiter waits on limiter if non-nil.
func WaitLimiter(ctx context.Context, l Limiter) error {
	if l == nil {
		return nil
	}
	return l.Wait(ctx)
}

// Optional distinguishes omitted JSON fields from explicit null and present values.
type Optional[T any] struct {
	Set   bool
	Null  bool
	Value T
}

// UnmarshalJSON tracks whether a field was explicitly set and whether it was JSON null.
func (o *Optional[T]) UnmarshalJSON(data []byte) error {
	o.Set = true
	if bytes.Equal(bytes.TrimSpace(data), []byte("null")) {
		o.Null = true
		var zero T
		o.Value = zero
		return nil
	}
	o.Null = false
	return json.Unmarshal(data, &o.Value)
}

// CloneStrings copies s into a guaranteed non-nil []string (so Firestore and JSON encode [] rather than null).
func CloneStrings(s []string) []string {
	out := make([]string, len(s))
	copy(out, s)
	return out
}

// IsPythonSpace matches Python's str.isspace() (Unicode whitespace plus ASCII 0x1c-0x1f separators).
func IsPythonSpace(r rune) bool {
	return unicode.IsSpace(r) || (r >= 0x1c && r <= 0x1f)
}

// CollapseUnicodeSpaces trims and collapses all Python/Unicode whitespace runs into single ASCII spaces.
func CollapseUnicodeSpaces(s string) string {
	return strings.Join(strings.FieldsFunc(s, IsPythonSpace), " ")
}

var controlCharRe = regexp.MustCompile(`[\x00-\x1f\x7f]+`)

// SafeLogValue strips control characters before embedding untrusted text in log lines.
func SafeLogValue(value string) string {
	return strings.TrimSpace(controlCharRe.ReplaceAllString(value, " "))
}

// SanitizeTheme strips control chars, collapses Unicode whitespace, and caps length at maxLength runes.
func SanitizeTheme(theme *string, maxLength int) *string {
	if theme == nil {
		return nil
	}
	cleaned := CollapseUnicodeSpaces(controlCharRe.ReplaceAllString(*theme, " "))
	if cleaned == "" {
		return nil
	}
	runes := []rune(cleaned)
	if len(runes) > maxLength {
		cleaned = string(runes[:maxLength])
	}
	return &cleaned
}

// ModelSettings holds Gemini model configuration attached to games and requests.
type ModelSettings struct {
	ModelName                  string  `json:"model_name"`
	ModelThinkingLevel         string  `json:"model_thinking_level"`
	ModelGenerationTemperature float64 `json:"model_generation_temperature"`
}

func toStrictInt(v any) (int, bool) {
	switch n := v.(type) {
	case int:
		return n, true
	case int32:
		return int(n), true
	case int64:
		if n < math.MinInt || n > math.MaxInt {
			return 0, false
		}
		return int(n), true
	case float64:
		if math.IsNaN(n) || math.IsInf(n, 0) || math.Trunc(n) != n {
			return 0, false
		}
		if n < float64(math.MinInt64) || n >= float64(math.MaxInt64) {
			return 0, false
		}
		return int(n), true
	default:
		return 0, false
	}
}

func toIntDefault(m map[string]any, key string, def int) (int, error) {
	v, ok := m[key]
	if !ok {
		return def, nil
	}
	if v == nil {
		return 0, fmt.Errorf("%s must be an integer, not null", key)
	}
	n, ok := toStrictInt(v)
	if !ok {
		return 0, fmt.Errorf("%s must be an integer", key)
	}
	return n, nil
}

func toNonNegIntDefault(m map[string]any, key string, def int) (int, error) {
	n, err := toIntDefault(m, key, def)
	if err != nil {
		return 0, err
	}
	if n < 0 {
		return 0, fmt.Errorf("%s must be >= 0", key)
	}
	return n, nil
}

func toFloatDefault(m map[string]any, key string, def float64) (float64, error) {
	v, ok := m[key]
	if !ok {
		return def, nil
	}
	if v == nil {
		return 0, fmt.Errorf("%s must be a number, not null", key)
	}
	switch n := v.(type) {
	case float64:
		if math.IsNaN(n) || math.IsInf(n, 0) {
			return 0, fmt.Errorf("%s must be finite", key)
		}
		return n, nil
	case float32:
		f := float64(n)
		if math.IsNaN(f) || math.IsInf(f, 0) {
			return 0, fmt.Errorf("%s must be finite", key)
		}
		return f, nil
	case int:
		return float64(n), nil
	case int32:
		return float64(n), nil
	case int64:
		return float64(n), nil
	default:
		return 0, fmt.Errorf("%s must be a number", key)
	}
}

func toBoolDefault(m map[string]any, key string, def bool) (bool, error) {
	v, ok := m[key]
	if !ok {
		return def, nil
	}
	if v == nil {
		return false, fmt.Errorf("%s must be a boolean, not null", key)
	}
	b, ok := v.(bool)
	if !ok {
		return false, fmt.Errorf("%s must be a boolean", key)
	}
	return b, nil
}

func toStringDefault(m map[string]any, key, def string, coerceNilToEmpty bool) (string, error) {
	v, ok := m[key]
	if !ok {
		return def, nil
	}
	if v == nil {
		if coerceNilToEmpty {
			return "", nil
		}
		return "", fmt.Errorf("%s must be a string, not null", key)
	}
	s, ok := v.(string)
	if !ok {
		return "", fmt.Errorf("%s must be a string", key)
	}
	return s, nil
}

func toStringSlice(v any, allowNilEmpty bool) ([]string, error) {
	if v == nil {
		if allowNilEmpty {
			return []string{}, nil
		}
		return nil, fmt.Errorf("missing list")
	}
	switch s := v.(type) {
	case []string:
		return CloneStrings(s), nil
	case []any:
		out := make([]string, 0, len(s))
		for _, item := range s {
			str, ok := item.(string)
			if !ok {
				return nil, fmt.Errorf("list contains non-string element")
			}
			out = append(out, str)
		}
		return out, nil
	default:
		return nil, fmt.Errorf("expected list of strings, got %T", v)
	}
}

func nonFalsyIDFromAny(v any) string {
	switch s := v.(type) {
	case string:
		return s
	case int:
		if s == 0 {
			return ""
		}
		return fmt.Sprintf("%d", s)
	case int64:
		if s == 0 {
			return ""
		}
		return fmt.Sprintf("%d", s)
	case float64:
		if s == 0 {
			return ""
		}
		if math.Trunc(s) == s {
			return fmt.Sprintf("%.0f", s)
		}
		return fmt.Sprintf("%v", s)
	default:
		return ""
	}
}
