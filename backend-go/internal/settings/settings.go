package settings

import (
	"bufio"
	"encoding/json"
	"fmt"
	"math"
	"os"
	"strconv"
	"strings"
)

// DefaultAllowedModels lists the Vertex AI model IDs clients may select by default.
var DefaultAllowedModels = []string{
	"gemini-4-hydrogen",
	"gemini-4-neon",
	"gemini-4-carbon",
	"gemini-3.1-pro-preview",
	"gemini-3-flash-preview",
}

// SecretString wraps a sensitive string so accidental formatting or marshaling redacts it.
type SecretString string

// Value returns the underlying raw secret value.
func (s SecretString) Value() string {
	return string(s)
}

// String implements fmt.Stringer with redaction.
func (s SecretString) String() string {
	if s == "" {
		return ""
	}
	return "**********"
}

// GoString implements fmt.GoStringer with redaction.
func (s SecretString) GoString() string {
	return fmt.Sprintf("SecretString(%q)", s.String())
}

// MarshalJSON implements json.Marshaler with redaction.
func (s SecretString) MarshalJSON() ([]byte, error) {
	return json.Marshal(s.String())
}

// Settings holds immutable runtime configuration mirroring backend/settings.
type Settings struct {
	DeploymentEnv              string
	AllowedHosts               []string
	GCloudProject              string
	GCloudLocation             string
	DevFirebaseDB              string
	SatFirebaseDB              string
	DBAsyncRate                int
	DBAsyncPeriod              int
	ModelName                  string
	AllowedModels              []string
	ModelThinkingLevel         string
	ModelGenerationTemperature float64
	ModelMaxOutputTokens       int
	ModelAsyncRate             int
	ModelAsyncPeriod           int
	ModelRetryAttempts         int
	ModelRetryInitialDelay     float64
	ModelRetryMaxDelay         float64
	ModelRetryExpBase          float64
	ModelRetryJitter           float64
	ModelRetryStatusCodes      []int
	MaxCreationRetries         int
	GenerationTimeoutSeconds   float64
	GenerationHeartbeatSeconds float64
	TabooCategoryLimit         int
	FewShotExampleCount        int
	SeedWordCount              int
	NConnections               int
	NEntries                   int
	MaxMistakes                int
	GoogleOAuthClientID        string
	SessionSecret              SecretString
	SessionTTLDays             int
	AllowedUsers               []string
	AdminEmails                []string
	AccessRequestWebhookURL    string
	AccessRequestWebhookToken  SecretString
	AllowlistCacheTTLSeconds   int
	StaticDir                  string
	ExamplesPath               string
	AuthRequired               *bool
	CookieSecure               *bool
	MaxRequestBodyBytes        int
	AuthRateLimitPerMinute     int
	GameCreateRateLimitPerHour int
	ForwardedAllowIPs          string
}

// Load reads Settings from process environment variables with fallback to ENV_FILE (default ".env").
// Matching Python pydantic-settings, an empty ENV_FILE falls back to ".env".
// Use LoadFrom for custom env file paths or lookup functions in tests.
func Load() (*Settings, error) {
	envFile := ".env"
	if v, ok := os.LookupEnv("ENV_FILE"); ok && v != "" {
		envFile = v
	}
	return LoadFrom(envFile, os.LookupEnv)
}

// LoadFrom reads Settings using the supplied dotenv file path (if non-empty and present)
// and lookup function (which takes precedence over the dotenv file).
func LoadFrom(envFile string, lookup func(string) (string, bool)) (*Settings, error) {
	fileVars := map[string]string{}
	if envFile != "" {
		if info, statErr := os.Stat(envFile); statErr == nil && !info.IsDir() {
			parsed, err := parseDotEnv(envFile, lookup)
			if err != nil {
				return nil, fmt.Errorf("read env file %q: %w", envFile, err)
			}
			fileVars = parsed
		}
	}

	get := func(key string) (string, bool) {
		if lookup != nil {
			if v, ok := lookup(key); ok {
				return v, true
			}
		}
		v, ok := fileVars[key]
		return v, ok
	}

	getStr := func(key, def string) string {
		if v, ok := get(key); ok {
			return v
		}
		return def
	}

	getInt := func(key string, def, minVal, maxVal int, hasMax bool) (int, error) {
		raw, ok := get(key)
		if !ok {
			return def, nil
		}
		v, err := strconv.Atoi(strings.TrimSpace(raw))
		if err != nil {
			return 0, fmt.Errorf("%s: invalid integer %q", key, raw)
		}
		if v < minVal || (hasMax && v > maxVal) {
			if hasMax {
				return 0, fmt.Errorf("%s: must be between %d and %d", key, minVal, maxVal)
			}
			return 0, fmt.Errorf("%s: must be >= %d", key, minVal)
		}
		return v, nil
	}

	getFloat := func(key string, def, minVal float64, strictMin bool, maxVal float64, hasMax bool) (float64, error) {
		raw, ok := get(key)
		if !ok {
			return def, nil
		}
		v, err := strconv.ParseFloat(strings.TrimSpace(raw), 64)
		if err != nil || math.IsNaN(v) || math.IsInf(v, 0) {
			return 0, fmt.Errorf("%s: invalid float %q", key, raw)
		}
		if (strictMin && v <= minVal) || (!strictMin && v < minVal) {
			return 0, fmt.Errorf("%s: value %v below minimum %v", key, v, minVal)
		}
		if hasMax && v > maxVal {
			return 0, fmt.Errorf("%s: value %v exceeds maximum %v", key, v, maxVal)
		}
		return v, nil
	}

	getOptBool := func(key string) (*bool, error) {
		raw, ok := get(key)
		if !ok || strings.TrimSpace(raw) == "" {
			return nil, nil
		}
		lower := strings.ToLower(strings.TrimSpace(raw))
		switch lower {
		case "1", "true", "t", "yes", "y", "on":
			b := true
			return &b, nil
		case "0", "false", "f", "no", "n", "off":
			b := false
			return &b, nil
		default:
			return nil, fmt.Errorf("%s: invalid boolean %q", key, raw)
		}
	}

	project, ok := get("GCLOUD_PROJECT")
	if !ok || project == "" {
		return nil, fmt.Errorf("GCLOUD_PROJECT: field required")
	}

	allowedHosts := []string{"http://localhost:5173", "http://127.0.0.1:5173"}
	if raw, ok := get("ALLOWED_HOSTS"); ok {
		parsed, isNull, err := parseStringList(raw)
		if err != nil {
			return nil, fmt.Errorf("ALLOWED_HOSTS: %w", err)
		}
		if !isNull {
			allowedHosts = parsed
		}
	}

	allowedModels := append([]string{}, DefaultAllowedModels...)
	if raw, ok := get("ALLOWED_MODELS"); ok {
		parsed, isNull, err := parseStringList(raw)
		if err != nil {
			return nil, fmt.Errorf("ALLOWED_MODELS: %w", err)
		}
		if !isNull {
			allowedModels = parsed
		}
	}

	retryCodes := []int{429, 500, 502, 503, 504}
	if raw, ok := get("MODEL_RETRY_STATUS_CODES"); ok {
		parsed, isNull, err := parseIntList(raw)
		if err != nil {
			return nil, fmt.Errorf("MODEL_RETRY_STATUS_CODES: %w", err)
		}
		if !isNull {
			retryCodes = parsed
		}
	}

	allowedUsers := []string{}
	if raw, ok := get("ALLOWED_USERS"); ok {
		parsed, isNull, err := parseStringList(raw)
		if err != nil {
			return nil, fmt.Errorf("ALLOWED_USERS: %w", err)
		}
		if !isNull {
			allowedUsers = parsed
		}
	}

	adminEmails := []string{}
	if raw, ok := get("ADMIN_EMAILS"); ok {
		parsed, isNull, err := parseStringList(raw)
		if err != nil {
			return nil, fmt.Errorf("ADMIN_EMAILS: %w", err)
		}
		if !isNull {
			adminEmails = parsed
		}
	}

	forwardedAllow := strings.TrimSpace(getStr("FORWARDED_ALLOW_IPS", "127.0.0.1"))
	if forwardedAllow == "" {
		forwardedAllow = "127.0.0.1"
	}

	var err error
	s := &Settings{
		DeploymentEnv:             getStr("DEPLOYMENT_ENV", "local"),
		AllowedHosts:              allowedHosts,
		GCloudProject:             project,
		GCloudLocation:            getStr("GCLOUD_LOCATION", "global"),
		DevFirebaseDB:             getStr("DEV_FIREBASE_DB", "connections-dev"),
		SatFirebaseDB:             getStr("SAT_FIREBASE_DB", "connections-sat"),
		ModelName:                 getStr("MODEL_NAME", "gemini-4-hydrogen"),
		AllowedModels:             allowedModels,
		ModelThinkingLevel:        getStr("MODEL_THINKING_LEVEL", "LOW"),
		ModelRetryStatusCodes:     retryCodes,
		GoogleOAuthClientID:       getStr("GOOGLE_OAUTH_CLIENT_ID", ""),
		SessionSecret:             SecretString(getStr("SESSION_SECRET", "")),
		AllowedUsers:              allowedUsers,
		AdminEmails:               adminEmails,
		AccessRequestWebhookURL:   getStr("ACCESS_REQUEST_WEBHOOK_URL", ""),
		AccessRequestWebhookToken: SecretString(getStr("ACCESS_REQUEST_WEBHOOK_TOKEN", "")),
		StaticDir:                 getStr("STATIC_DIR", ""),
		ExamplesPath:              getStr("EXAMPLES_PATH", ""),
		ForwardedAllowIPs:         forwardedAllow,
	}

	if s.DBAsyncRate, err = getInt("DB_ASYNC_RATE", 100, 1, 0, false); err != nil {
		return nil, err
	}
	if s.DBAsyncPeriod, err = getInt("DB_ASYNC_PERIOD", 60, 1, 0, false); err != nil {
		return nil, err
	}
	if s.ModelGenerationTemperature, err = getFloat("MODEL_GENERATION_TEMPERATURE", 1.0, 0.0, false, 2.0, true); err != nil {
		return nil, err
	}
	if s.ModelMaxOutputTokens, err = getInt("MODEL_MAX_OUTPUT_TOKENS", 8192, 1024, 65536, true); err != nil {
		return nil, err
	}
	if s.ModelAsyncRate, err = getInt("MODEL_ASYNC_RATE", 100, 1, 0, false); err != nil {
		return nil, err
	}
	if s.ModelAsyncPeriod, err = getInt("MODEL_ASYNC_PERIOD", 60, 1, 0, false); err != nil {
		return nil, err
	}
	if s.ModelRetryAttempts, err = getInt("MODEL_RETRY_ATTEMPTS", 5, 1, 10, true); err != nil {
		return nil, err
	}
	if s.ModelRetryInitialDelay, err = getFloat("MODEL_RETRY_INITIAL_DELAY", 1.0, 0.0, true, 0, false); err != nil {
		return nil, err
	}
	if s.ModelRetryMaxDelay, err = getFloat("MODEL_RETRY_MAX_DELAY", 10.0, 0.0, true, 0, false); err != nil {
		return nil, err
	}
	if s.ModelRetryExpBase, err = getFloat("MODEL_RETRY_EXP_BASE", 2.0, 1.0, true, 0, false); err != nil {
		return nil, err
	}
	if s.ModelRetryJitter, err = getFloat("MODEL_RETRY_JITTER", 0.5, 0.0, false, 0, false); err != nil {
		return nil, err
	}
	if s.MaxCreationRetries, err = getInt("MAX_CREATION_RETRIES", 5, 0, 5, true); err != nil {
		return nil, err
	}
	if s.GenerationTimeoutSeconds, err = getFloat("GENERATION_TIMEOUT_SECONDS", 120.0, 0.0, true, 540.0, true); err != nil {
		return nil, err
	}
	if s.GenerationHeartbeatSeconds, err = getFloat("GENERATION_HEARTBEAT_SECONDS", 2.0, 0.1, true, 30.0, true); err != nil {
		return nil, err
	}
	if s.TabooCategoryLimit, err = getInt("TABOO_CATEGORY_LIMIT", 80, 0, 500, true); err != nil {
		return nil, err
	}
	if s.FewShotExampleCount, err = getInt("FEW_SHOT_EXAMPLE_COUNT", 5, 0, 20, true); err != nil {
		return nil, err
	}
	if s.SeedWordCount, err = getInt("SEED_WORD_COUNT", 5, 0, 20, true); err != nil {
		return nil, err
	}
	if s.NConnections, err = getInt("N_CONNECTIONS", 4, 2, 4, true); err != nil {
		return nil, err
	}
	if s.NEntries, err = getInt("N_ENTRIES", 4, 2, 6, true); err != nil {
		return nil, err
	}
	if s.MaxMistakes, err = getInt("MAX_MISTAKES", 4, 1, 10, true); err != nil {
		return nil, err
	}
	if s.SessionTTLDays, err = getInt("SESSION_TTL_DAYS", 14, 1, 90, true); err != nil {
		return nil, err
	}
	if s.AllowlistCacheTTLSeconds, err = getInt("ALLOWLIST_CACHE_TTL_SECONDS", 15, 1, 300, true); err != nil {
		return nil, err
	}
	if s.AuthRequired, err = getOptBool("AUTH_REQUIRED"); err != nil {
		return nil, err
	}
	if s.CookieSecure, err = getOptBool("COOKIE_SECURE"); err != nil {
		return nil, err
	}
	if s.MaxRequestBodyBytes, err = getInt("MAX_REQUEST_BODY_BYTES", 65536, 4096, 1048576, true); err != nil {
		return nil, err
	}
	if s.AuthRateLimitPerMinute, err = getInt("AUTH_RATE_LIMIT_PER_MINUTE", 30, 1, 1000, true); err != nil {
		return nil, err
	}
	if s.GameCreateRateLimitPerHour, err = getInt("GAME_CREATE_RATE_LIMIT_PER_HOUR", 30, 1, 1000, true); err != nil {
		return nil, err
	}

	return s, nil
}

func parseDotEnv(path string, lookup func(string) (string, bool)) (map[string]string, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()

	var lines []string
	scanner := bufio.NewScanner(f)
	scanner.Buffer(make([]byte, 0, 4096), 1024*1024)
	for scanner.Scan() {
		lines = append(lines, scanner.Text())
	}
	if err := scanner.Err(); err != nil {
		return nil, err
	}
	if len(lines) > 0 {
		lines[0] = strings.TrimPrefix(lines[0], "\ufeff")
	}

	out := make(map[string]string)
	for i := 0; i < len(lines); i++ {
		line := strings.TrimSpace(lines[i])
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		if strings.HasPrefix(line, "export") && len(line) > 6 && (line[6] == ' ' || line[6] == '\t') {
			line = strings.TrimSpace(line[6:])
		}
		eq := strings.IndexByte(line, '=')
		if eq <= 0 {
			continue
		}
		key := strings.TrimSpace(line[:eq])
		rawVal := strings.TrimLeft(line[eq+1:], " \t")

		if len(rawVal) > 0 && (rawVal[0] == '"' || rawVal[0] == '\'') {
			quote := rawVal[0]
			var buf strings.Builder
			rest := rawVal[1:]
			closed := false
			for {
				for j := 0; j < len(rest); j++ {
					ch := rest[j]
					if quote == '"' && ch == '\\' && j+1 < len(rest) {
						next := rest[j+1]
						j++
						switch next {
						case 'a':
							buf.WriteByte('\a')
						case 'b':
							buf.WriteByte('\b')
						case 'f':
							buf.WriteByte('\f')
						case 'n':
							buf.WriteByte('\n')
						case 'r':
							buf.WriteByte('\r')
						case 't':
							buf.WriteByte('\t')
						case 'v':
							buf.WriteByte('\v')
						case '"', '\'', '\\':
							buf.WriteByte(next)
						default:
							buf.WriteByte('\\')
							buf.WriteByte(next)
						}
						continue
					}
					if ch == quote {
						closed = true
						break
					}
					buf.WriteByte(ch)
				}
				if closed || i+1 >= len(lines) {
					break
				}
				buf.WriteByte('\n')
				i++
				rest = lines[i]
			}
			val := buf.String()
			if quote == '"' {
				val = interpolateEnv(val, lookup, out)
			}
			out[key] = val
			continue
		}

		// Unquoted value: strip inline comment preceded by whitespace.
		for j := 0; j < len(rawVal); j++ {
			if rawVal[j] == '#' && (j == 0 || rawVal[j-1] == ' ' || rawVal[j-1] == '\t') {
				rawVal = rawVal[:j]
				break
			}
		}
		out[key] = interpolateEnv(strings.TrimSpace(rawVal), lookup, out)
	}
	return out, nil
}

func interpolateEnv(val string, lookup func(string) (string, bool), fileVars map[string]string) string {
	return os.Expand(val, func(name string) string {
		if lookup != nil {
			if v, ok := lookup(name); ok {
				return v
			}
		}
		if v, ok := fileVars[name]; ok {
			return v
		}
		return ""
	})
}

func unwrapQuotes(raw string) string {
	s := strings.TrimSpace(raw)
	for len(s) >= 2 {
		if s[0] == '\'' && s[len(s)-1] == '\'' {
			s = strings.TrimSpace(s[1 : len(s)-1])
			continue
		}
		if s[0] == '"' && s[len(s)-1] == '"' {
			if unq, err := strconv.Unquote(s); err == nil {
				s = strings.TrimSpace(unq)
				continue
			}
		}
		break
	}
	return s
}

func parseStringList(raw string) ([]string, bool, error) {
	cleaned := unwrapQuotes(raw)
	if cleaned == "null" {
		return nil, true, nil
	}
	if cleaned == "" {
		return nil, false, fmt.Errorf("expected JSON array")
	}
	if strings.HasPrefix(cleaned, "[") {
		var ptrs []*string
		if err := json.Unmarshal([]byte(cleaned), &ptrs); err != nil {
			return nil, false, fmt.Errorf("invalid JSON string list: %w", err)
		}
		items := make([]string, len(ptrs))
		for i, p := range ptrs {
			if p == nil {
				return nil, false, fmt.Errorf("list element %d must be a string, not null", i)
			}
			items[i] = *p
		}
		return items, false, nil
	}
	return nil, false, fmt.Errorf("expected JSON array")
}

func parseIntList(raw string) ([]int, bool, error) {
	cleaned := unwrapQuotes(raw)
	if cleaned == "null" {
		return nil, true, nil
	}
	if cleaned == "" {
		return nil, false, fmt.Errorf("expected JSON array")
	}
	if strings.HasPrefix(cleaned, "[") {
		var ptrs []*int
		if err := json.Unmarshal([]byte(cleaned), &ptrs); err != nil {
			return nil, false, fmt.Errorf("invalid JSON int list: %w", err)
		}
		items := make([]int, len(ptrs))
		for i, p := range ptrs {
			if p == nil {
				return nil, false, fmt.Errorf("list element %d must be an integer, not null", i)
			}
			items[i] = *p
		}
		return items, false, nil
	}
	return nil, false, fmt.Errorf("expected JSON array")
}
