package settings

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestLoadFromRequiresProjectAndParsesDefaults(t *testing.T) {
	if _, err := LoadFrom("", func(string) (string, bool) { return "", false }); err == nil {
		t.Fatal("expected error when GCLOUD_PROJECT is missing")
	}

	env := map[string]string{
		"GCLOUD_PROJECT": "demo-project",
	}
	cfg, err := LoadFrom("", func(k string) (string, bool) {
		v, ok := env[k]
		return v, ok
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if cfg.DeploymentEnv != "local" || cfg.NConnections != 4 || cfg.AllowlistCacheTTLSeconds != 15 {
		t.Fatalf("unexpected defaults: %+v", cfg)
	}
	if len(cfg.AllowedHosts) != 2 || cfg.AllowedHosts[0] != "http://localhost:5173" {
		t.Fatalf("unexpected AllowedHosts default: %v", cfg.AllowedHosts)
	}
}

func TestLoadFromDotEnvAndPrecedenceAndSecretRedaction(t *testing.T) {
	dir := t.TempDir()
	envPath := filepath.Join(dir, ".env")
	content := strings.Join([]string{
		"GCLOUD_PROJECT=from-file",
		"ALLOWED_HOSTS='[\"https://a.example.com\", \"https://b.example.com\"]'",
		"SESSION_SECRET=super-secret-value-1234567890abcdef",
		"AUTH_REQUIRED=true",
		"MODEL_RETRY_STATUS_CODES=[429,503]",
	}, "\n")
	if err := os.WriteFile(envPath, []byte(content), 0o600); err != nil {
		t.Fatal(err)
	}

	overrides := map[string]string{"GCLOUD_PROJECT": "from-env"}
	cfg, err := LoadFrom(envPath, func(k string) (string, bool) {
		v, ok := overrides[k]
		return v, ok
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if cfg.GCloudProject != "from-env" {
		t.Fatalf("expected env override, got %q", cfg.GCloudProject)
	}
	if len(cfg.AllowedHosts) != 2 || cfg.AllowedHosts[1] != "https://b.example.com" {
		t.Fatalf("unexpected AllowedHosts: %v", cfg.AllowedHosts)
	}
	if cfg.AuthRequired == nil || !*cfg.AuthRequired {
		t.Fatal("expected AuthRequired=true")
	}
	if len(cfg.ModelRetryStatusCodes) != 2 || cfg.ModelRetryStatusCodes[0] != 429 {
		t.Fatalf("unexpected retry codes: %v", cfg.ModelRetryStatusCodes)
	}
	if cfg.SessionSecret.String() == cfg.SessionSecret.Value() || strings.Contains(fmt.Sprintf("%#v", cfg), "super-secret") {
		t.Fatal("SecretString leaked raw value in formatted output")
	}
	rawJSON, err := json.Marshal(cfg.SessionSecret)
	if err != nil || strings.Contains(string(rawJSON), "super-secret") {
		t.Fatalf("SecretString leaked raw value in JSON: %s (%v)", rawJSON, err)
	}
}

func TestDotEnvParityAndNullListHandling(t *testing.T) {
	dir := t.TempDir()
	envPath := filepath.Join(dir, ".env")
	content := "\ufeff" + strings.Join([]string{
		"BASE_HOST=example.com # inline comment",
		"export\tGCLOUD_PROJECT=proj-${BASE_HOST} # trailing",
		"GOOGLE_OAUTH_CLIENT_ID=\"cid-${OVERRIDE_PART}\" # quoted comment",
		"DEV_FIREBASE_DB=\"line1",
		"line2\"",
		"AUTH_REQUIRED=t",
		"COOKIE_SECURE=n",
		"ALLOWED_HOSTS=null",
		"FORWARDED_ALLOW_IPS=   ",
	}, "\n")
	if err := os.WriteFile(envPath, []byte(content), 0o600); err != nil {
		t.Fatal(err)
	}
	overrides := map[string]string{
		"OVERRIDE_PART": "from-env",
	}
	cfg, err := LoadFrom(envPath, func(k string) (string, bool) {
		v, ok := overrides[k]
		return v, ok
	})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if cfg.GCloudProject != "proj-example.com" {
		t.Fatalf("unexpected GCLOUD_PROJECT: %q", cfg.GCloudProject)
	}
	if cfg.GoogleOAuthClientID != "cid-from-env" {
		t.Fatalf("unexpected interpolated client ID: %q", cfg.GoogleOAuthClientID)
	}
	if cfg.DevFirebaseDB != "line1\nline2" {
		t.Fatalf("unexpected multiline value: %q", cfg.DevFirebaseDB)
	}
	if cfg.AuthRequired == nil || !*cfg.AuthRequired {
		t.Fatal("expected AUTH_REQUIRED=t to parse as true")
	}
	if cfg.CookieSecure == nil || *cfg.CookieSecure {
		t.Fatal("expected COOKIE_SECURE=n to parse as false")
	}
	if len(cfg.AllowedHosts) != 2 {
		t.Fatalf("expected ALLOWED_HOSTS=null to preserve defaults, got %v", cfg.AllowedHosts)
	}
	if cfg.ForwardedAllowIPs != "127.0.0.1" {
		t.Fatalf("expected blank FORWARDED_ALLOW_IPS to default to 127.0.0.1, got %q", cfg.ForwardedAllowIPs)
	}

	// Reject [null] and empty list strings.
	for _, bad := range []map[string]string{
		{"GCLOUD_PROJECT": "p", "ALLOWED_HOSTS": `[null]`},
		{"GCLOUD_PROJECT": "p", "ALLOWED_HOSTS": ``},
		{"GCLOUD_PROJECT": "p", "MODEL_RETRY_STATUS_CODES": `[429, null]`},
	} {
		if _, err := LoadFrom("", func(k string) (string, bool) { v, ok := bad[k]; return v, ok }); err == nil {
			t.Errorf("expected error for invalid list env %v", bad)
		}
	}

	// Directory passed as ENV_FILE is ignored rather than failing.
	if _, err := LoadFrom(dir, func(k string) (string, bool) {
		if k == "GCLOUD_PROJECT" {
			return "p", true
		}
		return "", false
	}); err != nil {
		t.Fatalf("expected directory envFile to be ignored, got %v", err)
	}
}
