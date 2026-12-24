package schemas

import (
	"fmt"
	"strings"
	"time"
)

// TimestampFormat is the fixed-width UTC timestamp string format matching Python's
// "%Y-%m-%dT%H:%M:%S.%fZ" so Firestore lexicographical ordering matches chronology.
const TimestampFormat = "2006-01-02T15:04:05.000000Z"

// NowTimestamp returns the current UTC time formatted as a fixed-width ISO string.
func NowTimestamp() string {
	return FormatTimestamp(time.Now().UTC())
}

// FormatTimestamp converts t to UTC and formats it with fixed 6-digit microseconds.
func FormatTimestamp(t time.Time) string {
	return t.UTC().Format(TimestampFormat)
}

var isoLayouts = []string{
	TimestampFormat,
	time.RFC3339Nano,
	time.RFC3339,
	"2006-01-02T15:04:05.999999999Z0700",
	"2006-01-02T15:04:05Z0700",
	"2006-01-02T15:04:05.999999999-07",
	"2006-01-02T15:04:05-07",
	"2006-01-02T15:04:05.999999999",
	"2006-01-02T15:04:05",
	"2006-01-02T15:04Z07:00",
	"2006-01-02T15:04Z0700",
	"2006-01-02T15:04",
	"2006-01-02 15:04:05.999999999Z07:00",
	"2006-01-02 15:04:05Z07:00",
	"2006-01-02 15:04:05.999999999Z0700",
	"2006-01-02 15:04:05Z0700",
	"2006-01-02 15:04:05.999999999",
	"2006-01-02 15:04:05",
	"2006-01-02 15:04",
	"20060102T150405.999999999Z07:00",
	"20060102T150405Z07:00",
	"20060102T150405.999999999Z0700",
	"20060102T150405Z0700",
	"20060102T150405.999999999",
	"20060102T150405",
	"2006-01-02",
	"20060102",
}

// ParseTimestamp parses an ISO-8601/RFC3339 timestamp string into UTC.
func ParseTimestamp(raw string) (time.Time, error) {
	if raw == "" {
		return time.Time{}, fmt.Errorf("empty timestamp")
	}
	norm := strings.NewReplacer("t", "T", "z", "Z").Replace(raw)
	for _, layout := range isoLayouts {
		if t, err := time.Parse(layout, norm); err == nil {
			return t.UTC(), nil
		}
	}
	return time.Time{}, fmt.Errorf("invalid ISO timestamp %q", raw)
}

// NormalizeTimestampValue converts a present string or time.Time from Firestore/JSON to fixed-width UTC string.
// Returns an error on explicit nil (callers handle omitted keys with NowTimestamp).
func NormalizeTimestampValue(v any) (string, error) {
	switch val := v.(type) {
	case nil:
		return "", fmt.Errorf("timestamp must not be null")
	case string:
		t, err := ParseTimestamp(val)
		if err != nil {
			return "", err
		}
		return FormatTimestamp(t), nil
	case time.Time:
		return FormatTimestamp(val), nil
	default:
		return "", fmt.Errorf("unsupported timestamp type %T", v)
	}
}
