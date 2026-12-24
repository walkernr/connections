package webapp

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"net/netip"
	"net/url"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/walkernr/connections/backend-go/internal/api"
	"github.com/walkernr/connections/backend-go/internal/generator"
	"github.com/walkernr/connections/backend-go/internal/schemas"
	"github.com/walkernr/connections/backend-go/internal/session"
	"github.com/walkernr/connections/backend-go/internal/settings"
	"google.golang.org/genai"
)

const testSecret = "0123456789abcdef0123456789abcdef0123456789abcdef"

func prodSettings(t *testing.T, staticDir string) *settings.Settings {
	t.Helper()
	cfg, err := settings.LoadFrom("", func(k string) (string, bool) {
		m := map[string]string{
			"DEPLOYMENT_ENV":             "gcp",
			"GCLOUD_PROJECT":             "test-project",
			"GOOGLE_OAUTH_CLIENT_ID":     "test-client.apps.googleusercontent.com",
			"SESSION_SECRET":             testSecret,
			"ALLOWED_HOSTS":              `["https://connections.example.com"]`,
			"ALLOWED_USERS":              `["owner@example.com"]`,
			"ADMIN_EMAILS":               `["owner@example.com"]`,
			"ACCESS_REQUEST_WEBHOOK_URL": "https://ntfy.example.com/topic",
			"STATIC_DIR":                 staticDir,
			"MAX_REQUEST_BODY_BYTES":     "4096",
		}
		v, ok := m[k]
		return v, ok
	})
	if err != nil {
		t.Fatal(err)
	}
	return cfg
}

type memAllowlistStore struct {
	mu      sync.Mutex
	emails  map[string]struct{}
	revoked map[string]float64
}

func newMemAllowlist(emails ...string) *memAllowlistStore {
	m := make(map[string]struct{}, len(emails))
	for _, e := range emails {
		m[e] = struct{}{}
	}
	return &memAllowlistStore{emails: m, revoked: map[string]float64{}}
}

func (s *memAllowlistStore) LoadAuthConfig(_ context.Context) ([]string, map[string]float64, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	out := make([]string, 0, len(s.emails))
	for e := range s.emails {
		out = append(out, e)
	}
	rev := make(map[string]float64, len(s.revoked))
	for k, v := range s.revoked {
		rev[k] = v
	}
	return out, rev, nil
}
func (s *memAllowlistStore) SetRevokedBefore(_ context.Context, key string, at float64) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.revoked[key] = at
	return nil
}
func (s *memAllowlistStore) AddAllowedEmail(_ context.Context, email string) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.emails[email] = struct{}{}
	return nil
}
func (s *memAllowlistStore) RemoveAllowedEmail(_ context.Context, email, key string, at float64) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	delete(s.emails, email)
	s.revoked[key] = at
	return nil
}

type memAccessReqStore struct {
	mu   sync.Mutex
	docs map[string]map[string]any
}

func (s *memAccessReqStore) GetRequest(_ context.Context, email string) (map[string]any, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.docs[email], nil
}
func (s *memAccessReqStore) CreateRequest(_ context.Context, email string, rec map[string]any) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if _, exists := s.docs[email]; exists {
		return schemas.ErrAlreadyExists
	}
	cp := make(map[string]any, len(rec))
	for k, v := range rec {
		cp[k] = v
	}
	s.docs[email] = cp
	return nil
}
func (s *memAccessReqStore) SetRequest(_ context.Context, email string, rec map[string]any, merge bool) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	cur := map[string]any{}
	if merge && s.docs[email] != nil {
		for k, v := range s.docs[email] {
			cur[k] = v
		}
	}
	for k, v := range rec {
		cur[k] = v
	}
	s.docs[email] = cur
	return nil
}
func (s *memAccessReqStore) ListPendingRequests(_ context.Context, _ int) ([]map[string]any, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	var out []map[string]any
	for _, d := range s.docs {
		if d["status"] == "pending" {
			out = append(out, d)
		}
	}
	return out, nil
}
func (s *memAccessReqStore) CountPendingRequests(ctx context.Context) (int, error) {
	list, err := s.ListPendingRequests(ctx, 100)
	return len(list), err
}

type memGameStore struct {
	games  []*schemas.Game
	states map[string]*schemas.GameState // key: playerID + "|" + gameID
	cfg    *settings.Settings
}

func (s *memGameStore) LoadGame(_ context.Context, gid string) (*schemas.Game, error) {
	for _, g := range s.games {
		if g.GameID == gid {
			return g, nil
		}
	}
	return nil, schemas.ErrDocumentNotFound
}
func (s *memGameStore) LoadGameState(_ context.Context, pid, gid string) (*schemas.GameState, error) {
	gs, ok := s.states[pid+"|"+gid]
	if !ok {
		return nil, schemas.ErrDocumentNotFound
	}
	return gs, nil
}
func (s *memGameStore) ListGamesPage(_ context.Context, cursor string, limit int) ([]map[string]any, error) {
	ordered := append([]*schemas.Game(nil), s.games...)
	sort.Slice(ordered, func(i, j int) bool { return ordered[i].Timestamp > ordered[j].Timestamp })
	var out []map[string]any
	for _, g := range ordered {
		if cursor != "" && g.Timestamp >= cursor {
			continue
		}
		out = append(out, g.ToMap())
		if len(out) >= limit {
			break
		}
	}
	return out, nil
}
func (s *memGameStore) GetGameStatesBatch(_ context.Context, pid string, gids []string) (map[string]map[string]any, error) {
	out := map[string]map[string]any{}
	for _, gid := range gids {
		if gs, ok := s.states[pid+"|"+gid]; ok {
			out[gid] = gs.ToMap()
		}
	}
	return out, nil
}

type memPlayerStore struct {
	players map[string]*schemas.Player
}

func (s *memPlayerStore) LoadPlayer(_ context.Context, pid string) (*schemas.Player, error) {
	p, ok := s.players[pid]
	if !ok {
		return nil, schemas.ErrDocumentNotFound
	}
	return p, nil
}
func (s *memPlayerStore) CreatePlayer(_ context.Context, p *schemas.Player) error {
	if _, ok := s.players[p.PlayerID]; ok {
		return schemas.ErrAlreadyExists
	}
	s.players[p.PlayerID] = p
	return nil
}

func TestTokensFailClosedAndStartupValidation(t *testing.T) {
	tok, err := api.CreateSessionToken("Alice@Example.com", testSecret, 60)
	if err != nil {
		t.Fatal(err)
	}
	if got := api.VerifySessionToken(tok, testSecret); got != "alice@example.com" {
		t.Fatalf("unexpected email: %q", got)
	}
	if api.VerifySessionToken(tok+"x", testSecret) != "" || api.VerifySessionToken("bad-✓.sig", testSecret) != "" {
		t.Fatal("tampered/non-ASCII token accepted")
	}
	expired, _ := api.CreateSessionToken("alice@example.com", testSecret, -1)
	if api.VerifySessionToken(expired, testSecret) != "" {
		t.Fatal("expired token accepted")
	}
	reqTok, err := api.CreateAccessRequestToken("bob@example.com", "Bob", testSecret, 60)
	if err != nil || api.VerifySessionToken(reqTok, testSecret) != "" {
		t.Fatal("access request token must not verify as session token")
	}
	id := api.VerifyAccessRequestToken(reqTok, testSecret)
	if id == nil || id.Email != "bob@example.com" || id.Name != "Bob" {
		t.Fatalf("unexpected request token identity: %+v", id)
	}

	// Cross-language interop vectors generated by Python backend/api/src/api/auth.py.
	pySession := "eyJlbWFpbCI6ImFsaWNlQGV4YW1wbGUuY29tIiwiZXhwIjo0MTAyNDQ0ODAwLCJpYXQiOjE3MDAwMDAwMDB9.ZihUYjM_naZSVYvERG6IVNYMCcqKhGVBs7hxx7Q5lOY"
	if got := api.VerifySessionToken(pySession, testSecret); got != "alice@example.com" {
		t.Fatalf("Go failed to verify Python session token: got %q", got)
	}
	pyReq := "req.eyJlbWFpbCI6ImJvYkBleGFtcGxlLmNvbSIsImV4cCI6NDEwMjQ0NDgwMCwiaWF0IjoxNzAwMDAwMDAwLCJuYW1lIjoiQm9iIiwicHVycG9zZSI6ImFjY2Vzc19yZXF1ZXN0In0.IfOTfGrev8gtNzOdslTzF0VJ-07KqqG1blyYPDpQt04"
	if pyID := api.VerifyAccessRequestToken(pyReq, testSecret); pyID == nil || pyID.Email != "bob@example.com" || pyID.Name != "Bob" {
		t.Fatalf("Go failed to verify Python access-request token: got %+v", pyID)
	}

	cfg := prodSettings(t, "")
	if err := ValidateRuntimeSecuritySettings(cfg); err != nil {
		t.Fatalf("valid prod settings rejected: %v", err)
	}
	cfg.AllowedHosts = []string{}
	if err := ValidateRuntimeSecuritySettings(cfg); err != nil {
		t.Fatalf("empty ALLOWED_HOSTS should warn but pass for first-time deploy: %v", err)
	}
	cfg.AllowedHosts = []string{"*"}
	if err := ValidateRuntimeSecuritySettings(cfg); err == nil {
		t.Fatal("wildcard ALLOWED_HOSTS should fail")
	}
	cfg.AllowedHosts = []string{"http://insecure.example.com"}
	if err := ValidateRuntimeSecuritySettings(cfg); err == nil {
		t.Fatal("non-HTTPS ALLOWED_HOSTS in secure env should fail")
	}
	cfg.AllowedHosts = []string{"https://connections.example.com"}
	cfg.SessionSecret = "short"
	if err := ValidateRuntimeSecuritySettings(cfg); err == nil {
		t.Fatal("short SESSION_SECRET should fail")
	}
}

func TestHTTPMiddlewareSPAHeadersAndBodyLimit(t *testing.T) {
	staticDir := t.TempDir()
	_ = os.MkdirAll(filepath.Join(staticDir, "_app", "immutable"), 0o755)
	_ = os.WriteFile(filepath.Join(staticDir, "index.html"), []byte(
		`<!doctype html><html><head><script>console.log(1)</script><script>console.log(2)</script></head><body>ok</body></html>`,
	), 0o644)
	_ = os.WriteFile(filepath.Join(staticDir, "_app", "immutable", "chunk.js"), []byte("export const x=1;"), 0o644)
	_ = os.WriteFile(filepath.Join(staticDir, "favicon.svg"), []byte("<svg/>"), 0o644)

	cfg := prodSettings(t, staticDir)
	handler := NewHandler(Dependencies{
		Cfg:            cfg,
		Allowlist:      api.NewAllowlistManager(newMemAllowlist("owner@example.com"), []string{"owner@example.com"}, 15),
		AccessRequests: &api.AccessRequestManager{Store: &memAccessReqStore{docs: map[string]map[string]any{}}},
		PlayerStore:    &memPlayerStore{players: map[string]*schemas.Player{}},
		GameStore:      &memGameStore{cfg: cfg, states: map[string]*schemas.GameState{}},
		Session:        &session.Session{},
	})

	rec := httptest.NewRecorder()
	handler.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/healthz", nil))
	if rec.Code != 200 || !strings.Contains(rec.Body.String(), `"ok"`) {
		t.Fatalf("healthz failed: %d %s", rec.Code, rec.Body.String())
	}
	if rec.Header().Get("X-Frame-Options") != "DENY" ||
		!strings.Contains(rec.Header().Get("Strict-Transport-Security"), "max-age=31536000") ||
		rec.Header().Get("Cross-Origin-Opener-Policy") != "same-origin-allow-popups" {
		t.Fatalf("missing security headers: %v", rec.Header())
	}
	if strings.Count(rec.Header().Get("Content-Security-Policy"), "sha256-") != 2 {
		t.Fatalf("expected 2 CSP inline script hashes, got: %s", rec.Header().Get("Content-Security-Policy"))
	}

	// OpenAPI never served as JSON
	rec = httptest.NewRecorder()
	handler.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/openapi.json", nil))
	if strings.Contains(rec.Header().Get("Content-Type"), "application/json") {
		t.Fatal("openapi.json should not be served as JSON")
	}

	// Missing chunk -> 404; present chunk -> immutable; /index.html -> 200 no-cache
	rec = httptest.NewRecorder()
	handler.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/_app/immutable/missing.js", nil))
	if rec.Code != 404 {
		t.Fatalf("expected 404 for missing chunk, got %d", rec.Code)
	}
	rec = httptest.NewRecorder()
	handler.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/_app/immutable/chunk.js", nil))
	if rec.Code != 200 || !strings.Contains(rec.Header().Get("Cache-Control"), "immutable") {
		t.Fatalf("unexpected chunk response: %d %s", rec.Code, rec.Header().Get("Cache-Control"))
	}
	rec = httptest.NewRecorder()
	handler.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/index.html", nil))
	if rec.Code != 200 || rec.Header().Get("Cache-Control") != "no-cache" {
		t.Fatalf("unexpected /index.html response: %d %s", rec.Code, rec.Header().Get("Cache-Control"))
	}

	// Oversized /api/* POST -> 413 with security headers
	bigReq := httptest.NewRequest(http.MethodPost, "/api/auth/google", bytes.NewReader(bytes.Repeat([]byte("x"), 5000)))
	bigReq.Header.Set("Content-Type", "application/json")
	rec = httptest.NewRecorder()
	handler.ServeHTTP(rec, bigReq)
	if rec.Code != 413 || rec.Header().Get("X-Content-Type-Options") != "nosniff" {
		t.Fatalf("expected 413 with nosniff, got %d %v", rec.Code, rec.Header())
	}
}

func TestAuthAdminLifecycleBrowseAndFetchGuard(t *testing.T) {
	cfg := prodSettings(t, "")
	allowStore := newMemAllowlist("owner@example.com")
	reqStore := &memAccessReqStore{docs: map[string]map[string]any{}}
	gStore := &memGameStore{
		cfg: cfg,
		games: []*schemas.Game{
			{GameGeneration: schemas.GameGeneration{GameID: "g1", PlayerID: "owner@example.com", Timestamp: "2026-01-01T00:00:01.000000Z", CreationTries: 1, GameSettings: schemas.GameSettings{NConnections: 4, NEntries: 4, MaxMistakes: 4}}},
			{GameGeneration: schemas.GameGeneration{GameID: "g2", PlayerID: "owner@example.com", Timestamp: "2026-01-01T00:00:02.000000Z", CreationTries: 1, GameSettings: schemas.GameSettings{NConnections: 4, NEntries: 4, MaxMistakes: 4}}},
		},
		states: map[string]*schemas.GameState{
			"owner@example.com|g2": {GameGeneration: schemas.GameGeneration{GameID: "g2", PlayerID: "owner@example.com", Timestamp: "2026-01-01T00:00:02.000000Z", CreationTries: 1}, Won: true, RemainingEntries: []string{}},
		},
	}
	webhookCalls := 0
	handler := NewHandler(Dependencies{
		Cfg:             cfg,
		Allowlist:       api.NewAllowlistManager(allowStore, []string{"owner@example.com"}, 15),
		AccessRequests:  &api.AccessRequestManager{Store: reqStore},
		AuthRateLimiter: api.NewSlidingWindowRateLimiter(30, time.Minute, 1000),
		GameStore:       gStore,
		PlayerStore:     &memPlayerStore{players: map[string]*schemas.Player{}},
		VerifyGoogle: func(_ context.Context, cred, _ string) (api.GoogleIdentity, error) {
			if cred == "owner-tok" {
				return api.GoogleIdentity{Email: "owner@example.com", Name: "Owner"}, nil
			}
			if cred == "alex-tok" {
				return api.GoogleIdentity{Email: "alex@example.com", Name: "Alex"}, nil
			}
			return api.GoogleIdentity{}, errors.New("bad token")
		},
		SendWebhook: func(context.Context, string, string, string, string, string, string) bool {
			webhookCalls++
			return true
		},
	})

	// Unlisted login -> 403 + request_token
	rec := httptest.NewRecorder()
	handler.ServeHTTP(rec, httptest.NewRequest(http.MethodPost, "/api/auth/google", strings.NewReader(`{"credential":"alex-tok"}`)))
	if rec.Code != 403 {
		t.Fatalf("expected 403 for unlisted user, got %d", rec.Code)
	}
	var unlisted map[string]any
	_ = json.Unmarshal(rec.Body.Bytes(), &unlisted)
	reqTok := unlisted["request_token"].(string)

	// Request access twice -> idempotent, only 1 webhook
	for i := 0; i < 2; i++ {
		rec = httptest.NewRecorder()
		body, _ := json.Marshal(map[string]string{"request_token": reqTok, "note": "Hi!"})
		handler.ServeHTTP(rec, httptest.NewRequest(http.MethodPost, "/api/auth/request-access", bytes.NewReader(body)))
		if rec.Code != 200 {
			t.Fatalf("request-access %d failed: %d %s", i, rec.Code, rec.Body.String())
		}
	}
	if webhookCalls != 1 {
		t.Fatalf("expected 1 webhook call, got %d", webhookCalls)
	}

	// Owner login -> sets __Host- cookies
	rec = httptest.NewRecorder()
	handler.ServeHTTP(rec, httptest.NewRequest(http.MethodPost, "/api/auth/google", strings.NewReader(`{"credential":"owner-tok"}`)))
	if rec.Code != 200 {
		t.Fatalf("owner login failed: %d", rec.Code)
	}
	cookies := rec.Result().Cookies()
	var sessCookie, csrfCookie *http.Cookie
	for _, c := range cookies {
		if c.Name == api.ProdSessionCookieName {
			sessCookie = c
		}
		if c.Name == api.ProdCSRFCookieName {
			csrfCookie = c
		}
	}
	if sessCookie == nil || csrfCookie == nil || !sessCookie.HttpOnly || !sessCookie.Secure || !csrfCookie.Secure {
		t.Fatalf("missing hardened cookies: %+v", cookies)
	}

	// Missing CSRF on POST /api/game/fetch -> 403
	req := httptest.NewRequest(http.MethodPost, "/api/game/fetch", strings.NewReader(`{"game_id":"g2"}`))
	req.AddCookie(sessCookie)
	rec = httptest.NewRecorder()
	handler.ServeHTTP(rec, req)
	if rec.Code != 403 {
		t.Fatalf("expected 403 missing CSRF, got %d", rec.Code)
	}

	// Fetch unfinished g1 -> 403; fetch won g2 -> 200 with masked creator
	doAuthedPost := func(path, body string) *httptest.ResponseRecorder {
		r := httptest.NewRequest(http.MethodPost, path, strings.NewReader(body))
		r.AddCookie(sessCookie)
		r.AddCookie(csrfCookie)
		r.Header.Set(api.CSRFHeaderName, csrfCookie.Value)
		w := httptest.NewRecorder()
		handler.ServeHTTP(w, r)
		return w
	}
	if w := doAuthedPost("/api/game/fetch", `{"game_id":"g1"}`); w.Code != 403 {
		t.Fatalf("expected 403 for unfinished game, got %d", w.Code)
	}
	w := doAuthedPost("/api/game/fetch", `{"game_id":"g2"}`)
	if w.Code != 200 || !strings.Contains(w.Body.String(), `"player_id":"owner"`) {
		t.Fatalf("expected masked owner on finished game, got %d %s", w.Code, w.Body.String())
	}

	// Browse pagination & invalid cursor
	req = httptest.NewRequest(http.MethodGet, "/api/game/browse?limit=1", nil)
	req.AddCookie(sessCookie)
	rec = httptest.NewRecorder()
	handler.ServeHTTP(rec, req)
	var page schemas.BrowsableGames
	_ = json.Unmarshal(rec.Body.Bytes(), &page)
	if !page.HasMore || len(page.Games) != 1 || page.Games[0].GameID != "g2" || page.Games[0].PlayerID != "owner" {
		t.Fatalf("unexpected browse page: %+v", page)
	}
	req = httptest.NewRequest(http.MethodGet, "/api/game/browse?cursor=not-a-date", nil)
	req.AddCookie(sessCookie)
	rec = httptest.NewRecorder()
	handler.ServeHTTP(rec, req)
	if rec.Code != 400 {
		t.Fatalf("expected 400 for invalid cursor, got %d", rec.Code)
	}

	// Approve Alex, refuse removing owner, then logout and verify revocation
	if w := doAuthedPost("/api/admin/access/approve", `{"email":"alex@example.com"}`); w.Code != 200 {
		t.Fatalf("approve failed: %d", w.Code)
	}
	if w := doAuthedPost("/api/admin/access/remove", `{"email":"owner@example.com"}`); w.Code != 400 {
		t.Fatalf("expected 400 removing owner, got %d", w.Code)
	}
	if w := doAuthedPost("/api/auth/logout", `{}`); w.Code != 200 {
		t.Fatalf("logout failed: %d", w.Code)
	}
	req = httptest.NewRequest(http.MethodGet, "/api/auth/me", nil)
	req.AddCookie(sessCookie)
	rec = httptest.NewRecorder()
	handler.ServeHTTP(rec, req)
	if rec.Code != 401 {
		t.Fatalf("expected revoked session to return 401 after logout, got %d", rec.Code)
	}
}

func TestWebhookSSRFAndDiscordPayload(t *testing.T) {
	ctx := context.Background()
	publicLookup := func(_ context.Context, _ string) ([]netip.Addr, error) {
		return []netip.Addr{netip.MustParseAddr("93.184.216.34")}, nil
	}
	for _, bad := range []string{
		"",
		"http://ntfy.sh/topic",
		"https://localhost/topic",
		"https://127.0.0.1/topic",
		"https://169.254.169.254/latest/meta-data",
		"https://10.0.0.1/topic",
		"https://100.64.0.1/topic",
		"https://[::ffff:127.0.0.1]/topic",
		"https://metadata.google.internal/x",
		"https://user:pass@ntfy.sh/topic",
		"https://ntfy.sh:8443/topic",
	} {
		if _, _, ok := api.ValidateWebhookURL(ctx, bad, publicLookup); ok {
			t.Errorf("expected SSRF URL %q to be blocked", bad)
		}
	}
	if u, h, ok := api.ValidateWebhookURL(ctx, "https://ntfy.sh/topic", publicLookup); !ok || u != "https://ntfy.sh/topic" || h != "ntfy.sh" {
		t.Fatalf("expected valid webhook URL to pass, got %q %q %v", u, h, ok)
	}
	privateLookup := func(_ context.Context, _ string) ([]netip.Addr, error) {
		return []netip.Addr{netip.MustParseAddr("169.254.169.254")}, nil
	}
	if _, _, ok := api.ValidateWebhookURL(ctx, "https://evil.example.com/hook", privateLookup); ok {
		t.Fatal("expected DNS-resolved metadata IP to be blocked")
	}

	client := api.DefaultWebhookClient("ntfy.sh", "93.184.216.34", time.Second)
	if err := client.CheckRedirect(nil, nil); !errors.Is(err, api.ErrWebhookRedirectDisabled) {
		t.Fatalf("expected ErrWebhookRedirectDisabled, got %v", err)
	}

	var gotAuth, gotPinned string
	var gotBody map[string]any
	ok := api.SendAccessRequestNotification(
		ctx,
		"https://discord.com/api/webhooks/123/secret",
		"tk_must_not_send",
		"u@example.com",
		"@everyone",
		"hi",
		"https://connections.example.com",
		func(_ context.Context, _ string) ([]netip.Addr, error) {
			return []netip.Addr{netip.MustParseAddr("162.159.135.232")}, nil
		},
		func(req *http.Request, pinnedIP string) (*http.Response, error) {
			gotAuth = req.Header.Get("Authorization")
			gotPinned = pinnedIP
			raw, _ := io.ReadAll(req.Body)
			_ = json.Unmarshal(raw, &gotBody)
			return &http.Response{StatusCode: 204, Body: io.NopCloser(strings.NewReader(""))}, nil
		},
	)
	if !ok || gotAuth != "" || gotPinned != "162.159.135.232" {
		t.Fatalf("unexpected Discord delivery: ok=%v auth=%q pinned=%q", ok, gotAuth, gotPinned)
	}
	am, _ := gotBody["allowed_mentions"].(map[string]any)
	if am == nil || len(am["parse"].([]any)) != 0 {
		t.Fatalf("expected allowed_mentions.parse=[], got %+v", gotBody)
	}
}

func TestRateLimiterConcurrencyGuardAndLocalMode(t *testing.T) {
	rl := api.NewSlidingWindowRateLimiter(2, time.Minute, 100)
	if ok, _ := rl.Check("1.2.3.4"); !ok {
		t.Fatal("1st request should pass")
	}
	if ok, _ := rl.Check("1.2.3.4"); !ok {
		t.Fatal("2nd request should pass")
	}
	if ok, retry := rl.Check("1.2.3.4"); ok || retry < 1 {
		t.Fatalf("3rd request should be blocked with retry>=1, got ok=%v retry=%d", ok, retry)
	}

	guard := api.NewConcurrentUserGuard(1)
	if !guard.TryAcquire("alice") || guard.TryAcquire("alice") {
		t.Fatal("guard should allow exactly 1 concurrent slot")
	}
	guard.Release("alice")
	if !guard.TryAcquire("alice") {
		t.Fatal("guard should allow re-acquire after release")
	}

	localCfg, err := settings.LoadFrom("", func(k string) (string, bool) {
		if k == "GCLOUD_PROJECT" {
			return "local-proj", true
		}
		return "", false
	})
	if err != nil {
		t.Fatal(err)
	}
	handler := NewHandler(Dependencies{
		Cfg:            localCfg,
		Allowlist:      api.NewAllowlistManager(newMemAllowlist(), nil, 15),
		AccessRequests: &api.AccessRequestManager{Store: &memAccessReqStore{docs: map[string]map[string]any{}}},
	})
	rec := httptest.NewRecorder()
	handler.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/api/auth/me", nil))
	if rec.Code != 200 || !strings.Contains(rec.Body.String(), `"email":"local-player"`) {
		t.Fatalf("expected local-player fallback, got %d %s", rec.Code, rec.Body.String())
	}
}

type blockingAllowlistStore struct {
	started    chan struct{}
	release    chan struct{}
	ctxErrSeen atomic.Value
}

func (b *blockingAllowlistStore) LoadAuthConfig(ctx context.Context) ([]string, map[string]float64, error) {
	select {
	case <-b.started:
	default:
		close(b.started)
	}
	select {
	case <-b.release:
		return []string{"fresh@example.com"}, map[string]float64{}, nil
	case <-ctx.Done():
		b.ctxErrSeen.Store(ctx.Err())
		return nil, nil, ctx.Err()
	}
}
func (b *blockingAllowlistStore) SetRevokedBefore(context.Context, string, float64) error { return nil }
func (b *blockingAllowlistStore) AddAllowedEmail(context.Context, string) error           { return nil }
func (b *blockingAllowlistStore) RemoveAllowedEmail(context.Context, string, string, float64) error {
	return nil
}

type trackingCloser struct {
	io.Reader
	closed bool
}

func (c *trackingCloser) Close() error {
	c.closed = true
	return nil
}

type stubSessionStore struct {
	player  *schemas.Player
	game    *schemas.Game
	lastPID string
	mu      sync.Mutex
}

func (s *stubSessionStore) LoadPlayer(_ context.Context, pid string) (*schemas.Player, error) {
	s.mu.Lock()
	s.lastPID = pid
	s.mu.Unlock()
	cp := *s.player
	cp.PlayerID = pid
	return &cp, nil
}
func (s *stubSessionStore) LoadGame(context.Context, string) (*schemas.Game, error) {
	return s.game, nil
}
func (s *stubSessionStore) LoadGameState(_ context.Context, pid, gid string) (*schemas.GameState, error) {
	s.mu.Lock()
	s.lastPID = pid
	s.mu.Unlock()
	gs := session.BuildInitialGameState(pid, s.game)
	gs.GameID = gid
	return gs, nil
}
func (s *stubSessionStore) CreateGameState(context.Context, *schemas.GameState) error { return nil }
func (s *stubSessionStore) RunTurnTransaction(_ context.Context, pid, gid string, fn func(*schemas.Player, *schemas.GameState) (*schemas.Player, *schemas.GameState, *schemas.ConnectionTurn, bool, error)) (*schemas.GameState, error) {
	s.mu.Lock()
	s.lastPID = pid
	s.mu.Unlock()
	p := *s.player
	p.PlayerID = pid
	gs := session.BuildInitialGameState(pid, s.game)
	gs.GameID = gid
	_, us, _, _, err := fn(&p, gs)
	return us, err
}

type stubGenModel struct {
	fn func(ctx context.Context) (*genai.GenerateContentResponse, error)
}

func (m *stubGenModel) GenerateContent(ctx context.Context, _ string, _ []*genai.Content, _ *genai.GenerateContentConfig) (*genai.GenerateContentResponse, error) {
	return m.fn(ctx)
}

type stubGenStore struct{}

func (stubGenStore) EnsurePlayerExists(context.Context, string) error          { return nil }
func (stubGenStore) SaveGame(context.Context, *schemas.Game) error             { return nil }
func (stubGenStore) IncrementPlayerGamesCreated(context.Context, string) error { return nil }

type deadlineFlushWriter struct {
	*httptest.ResponseRecorder
	mu        sync.Mutex
	deadlines []time.Time
	flushErr  error
}

func (w *deadlineFlushWriter) SetWriteDeadline(t time.Time) error {
	w.mu.Lock()
	w.deadlines = append(w.deadlines, t)
	w.mu.Unlock()
	return nil
}

func (w *deadlineFlushWriter) FlushError() error {
	return w.flushErr
}

func TestSecurityParitySSRFLogsClientIPAndAllowlist(t *testing.T) {
	ctx := context.Background()
	publicLookup := func(_ context.Context, _ string) ([]netip.Addr, error) {
		return []netip.Addr{netip.MustParseAddr("93.184.216.34")}, nil
	}
	for _, bad := range []string{
		"https://[64:ff9b:1::1]/topic",
		"https://[2002::1]/topic",
		"https://[2001:2::1]/topic",
		"https://[3fff::1]/topic",
		"https://[::127.0.0.1]/topic",
		"https://[::ffff:0:127.0.0.1]/topic",
		"https://[::ffff:0:0:127.0.0.1]/topic",
		"https://[fec0::1]/topic",
		"https://192.88.99.1/topic",
		"https://localhost./topic",
		"https://metadata.google.internal./x",
		"https://[2606::1%25eth0]/topic",
	} {
		if _, _, ok := api.ValidateWebhookURL(ctx, bad, publicLookup); ok {
			t.Errorf("expected SSRF URL %q to be blocked", bad)
		}
	}
	if _, _, ok := api.ValidateWebhookURL(ctx, "https://[2001:1::1]/topic", publicLookup); !ok {
		t.Fatal("expected Python 3.13 global exemption 2001:1::1 to be allowed")
	}

	// Secret webhook URL must never leak via *url.Error logs, and resp.Body must be closed on error.
	var logBuf bytes.Buffer
	prev := slog.Default()
	slog.SetDefault(slog.New(slog.NewTextHandler(&logBuf, nil)))
	defer slog.SetDefault(prev)

	secretURL := "https://ntfy.example.com/super-secret-topic-xyz"
	closer := &trackingCloser{Reader: strings.NewReader("redirect")}
	var sentBody string
	ok := api.SendAccessRequestNotification(
		ctx, secretURL, "", "u@example.com", "User", `say "hi"`, "", publicLookup,
		func(req *http.Request, _ string) (*http.Response, error) {
			raw, _ := io.ReadAll(req.Body)
			sentBody = string(raw)
			return &http.Response{StatusCode: 302, Body: closer}, &url.Error{
				Op:  "Post",
				URL: secretURL,
				Err: api.ErrWebhookRedirectDisabled,
			}
		},
	)
	if ok {
		t.Fatal("expected failed webhook delivery")
	}
	if !closer.closed {
		t.Fatal("expected resp.Body to be closed even when doReq returns an error")
	}
	if strings.Contains(logBuf.String(), "super-secret-topic-xyz") {
		t.Fatalf("webhook log leaked secret URL: %s", logBuf.String())
	}
	if !strings.Contains(sentBody, `Note: "say "hi""`) {
		t.Fatalf("expected Python-compatible unescaped note format, got %q", sentBody)
	}

	// ExtractClientIP: multi-header XFF, CIDR, IPv6 canonicalization, multi-hop trusted proxy.
	req := httptest.NewRequest(http.MethodGet, "/", nil)
	req.RemoteAddr = "10.0.0.5:1234"
	req.Header.Add("X-Forwarded-For", "198.51.100.9, 203.0.113.7:4444")
	req.Header.Add("X-Forwarded-For", "10.0.0.2")
	if got := api.ExtractClientIP(req, "10.0.0.0/8"); got != "203.0.113.7" {
		t.Fatalf("expected 203.0.113.7 after skipping trusted proxy, got %q", got)
	}
	if got := api.ExtractClientIP(req, "*"); got != "10.0.0.2" {
		t.Fatalf("expected rightmost IP 10.0.0.2 for wildcard, got %q", got)
	}
	v6Req := httptest.NewRequest(http.MethodGet, "/", nil)
	v6Req.RemoteAddr = "[0:0:0:0:0:0:0:1]:8080"
	v6Req.Header.Set("X-Forwarded-For", "2001:db8::0001")
	if got := api.ExtractClientIP(v6Req, "::1"); got != "2001:db8::1" {
		t.Fatalf("expected canonical IPv6 2001:db8::1, got %q", got)
	}

	// Detached allowlist refresh survives caller disconnect.
	bStore := &blockingAllowlistStore{started: make(chan struct{}), release: make(chan struct{})}
	mgr := api.NewAllowlistManager(bStore, []string{"boot@example.com"}, 15)
	reqCtx, cancel := context.WithCancel(context.Background())
	done := make(chan map[string]struct{}, 1)
	go func() {
		done <- mgr.GetAllowedEmails(reqCtx, true)
	}()
	<-bStore.started
	cancel()
	time.Sleep(20 * time.Millisecond)
	close(bStore.release)
	gotEmails := <-done
	if bStore.ctxErrSeen.Load() != nil {
		t.Fatalf("allowlist refresh was cancelled by caller: %v", bStore.ctxErrSeen.Load())
	}
	if _, exists := gotEmails["fresh@example.com"]; !exists {
		t.Fatalf("expected fresh@example.com in allowlist, got %v", gotEmails)
	}

	// VerifyGoogleIDToken rejects empty clientID; CurrentPlayerID fails closed on nil allowlist.
	if _, err := api.VerifyGoogleIDToken(ctx, "a.b.c", "   "); err == nil {
		t.Fatal("expected VerifyGoogleIDToken to reject empty clientID")
	}
	cfg := prodSettings(t, "")
	tok, _ := api.CreateSessionToken("owner@example.com", testSecret, 60)
	r := httptest.NewRequest(http.MethodGet, "/api/auth/me", nil)
	r.AddCookie(&http.Cookie{Name: api.ProdSessionCookieName, Value: tok})
	w := httptest.NewRecorder()
	if _, authed := api.CurrentPlayerID(w, r, cfg, nil); authed || w.Code != 500 {
		t.Fatalf("expected CurrentPlayerID to fail closed with 500 when allowlist is nil, got authed=%v code=%d", authed, w.Code)
	}

	// 31-rune multibyte SESSION_SECRET fails even though byte length > 32.
	cfg.SessionSecret = settings.SecretString(strings.Repeat("é", 31))
	if err := ValidateRuntimeSecuritySettings(cfg); err == nil {
		t.Fatal("expected 31-rune multibyte SESSION_SECRET to fail validation")
	}
}

func TestHTTPRouting405CORSSPASessionBrowseAndSSE(t *testing.T) {
	staticDir := t.TempDir()
	_ = os.MkdirAll(filepath.Join(staticDir, "_app"), 0o755)
	_ = os.WriteFile(filepath.Join(staticDir, "index.html"), []byte("<!doctype html><html><body>ok</body></html>"), 0o644)

	cfg := prodSettings(t, staticDir)
	sessStore := &stubSessionStore{
		player: &schemas.Player{PlayerID: "owner@example.com", Timestamp: schemas.NowTimestamp()},
		game: &schemas.Game{
			GameGeneration: schemas.GameGeneration{
				GameID:        "g1",
				PlayerID:      "owner@example.com",
				Timestamp:     schemas.NowTimestamp(),
				CreationTries: 1,
				GameSettings:  schemas.GameSettings{NConnections: 1, NEntries: 2, MaxMistakes: 4},
			},
			TrueConnections: []schemas.TrueConnection{
				{Difficulty: schemas.DifficultyStraightforward, Description: "D", Entries: []string{"A", "B"}},
			},
		},
	}
	var genCalled atomic.Int32
	gen := &generator.GameGenerator{
		Store: stubGenStore{},
		Model: &stubGenModel{fn: func(context.Context) (*genai.GenerateContentResponse, error) {
			genCalled.Add(1)
			return &genai.GenerateContentResponse{}, nil
		}},
		Cfg:              cfg,
		RecentCategories: generator.NewRecentCategories(10),
	}
	handler := NewHandler(Dependencies{
		Cfg:            cfg,
		Allowlist:      api.NewAllowlistManager(newMemAllowlist("owner@example.com"), []string{"owner@example.com"}, 15),
		AccessRequests: &api.AccessRequestManager{Store: &memAccessReqStore{docs: map[string]map[string]any{}}},
		GameStore:      &memGameStore{cfg: cfg, states: map[string]*schemas.GameState{}},
		PlayerStore:    &memPlayerStore{players: map[string]*schemas.Player{}},
		Session:        &session.Session{Store: sessStore},
		GameGenerator:  gen,
	})

	// 405 + Allow JSON on wrong method; 404 JSON on missing API route.
	rec := httptest.NewRecorder()
	handler.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/api/auth/google", nil))
	if rec.Code != 405 || !strings.Contains(rec.Header().Get("Allow"), "POST") ||
		!strings.Contains(rec.Header().Get("Content-Type"), "application/json") ||
		!strings.Contains(rec.Body.String(), `"Method Not Allowed"`) {
		t.Fatalf("unexpected 405 for GET /api/auth/google: code=%d allow=%q ct=%q body=%s",
			rec.Code, rec.Header().Get("Allow"), rec.Header().Get("Content-Type"), rec.Body.String())
	}
	rec = httptest.NewRecorder()
	handler.ServeHTTP(rec, httptest.NewRequest(http.MethodPost, "/healthz", nil))
	if rec.Code != 405 || !strings.Contains(rec.Header().Get("Allow"), "GET") {
		t.Fatalf("unexpected 405 for POST /healthz: code=%d allow=%q body=%s", rec.Code, rec.Header().Get("Allow"), rec.Body.String())
	}
	rec = httptest.NewRecorder()
	handler.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/api/does-not-exist", nil))
	if rec.Code != 404 || !strings.Contains(rec.Body.String(), `"Not Found"`) {
		t.Fatalf("unexpected 404 for unknown API route: %d %s", rec.Code, rec.Body.String())
	}
	// Vary: Origin present on non-preflight even without Origin header.
	if !strings.Contains(rec.Header().Get("Vary"), "Origin") {
		t.Fatalf("expected Vary: Origin on non-preflight response, got %q", rec.Header().Get("Vary"))
	}

	// SPA edge cases.
	rec = httptest.NewRecorder()
	handler.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/_app/", nil))
	if rec.Code != 404 {
		t.Fatalf("expected 404 for /_app/, got %d", rec.Code)
	}
	rec = httptest.NewRecorder()
	handler.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/favicon.ico/", nil))
	if rec.Code != 200 {
		t.Fatalf("expected 200 index.html for /favicon.ico/, got %d", rec.Code)
	}
	rec = httptest.NewRecorder()
	handler.ServeHTTP(rec, httptest.NewRequest(http.MethodPost, "/", nil))
	if rec.Code != 405 || !strings.Contains(rec.Header().Get("Allow"), "GET") {
		t.Fatalf("expected 405 + Allow for POST /, got %d allow=%q", rec.Code, rec.Header().Get("Allow"))
	}

	// CORS preflight checks.
	pre := httptest.NewRequest(http.MethodOptions, "/api/game/browse", nil)
	pre.Header.Set("Origin", "https://connections.example.com")
	pre.Header.Set("Access-Control-Request-Method", "POST")
	pre.Header.Set("Access-Control-Request-Headers", "Accept-Language, X-CSRF-Token")
	rec = httptest.NewRecorder()
	handler.ServeHTTP(rec, pre)
	if rec.Code != 200 || rec.Header().Get("Access-Control-Max-Age") != "600" ||
		rec.Header().Get("Access-Control-Allow-Origin") != "https://connections.example.com" {
		t.Fatalf("unexpected preflight response: %d %v", rec.Code, rec.Header())
	}
	badPre := httptest.NewRequest(http.MethodOptions, "/api/game/browse", nil)
	badPre.Header.Set("Origin", "https://connections.example.com")
	badPre.Header.Set("Access-Control-Request-Method", "post")
	rec = httptest.NewRecorder()
	handler.ServeHTTP(rec, badPre)
	if rec.Code != 400 {
		t.Fatalf("expected 400 for lowercase preflight method, got %d", rec.Code)
	}
	pnaPre := httptest.NewRequest(http.MethodOptions, "/api/game/browse", nil)
	pnaPre.Header.Set("Origin", "https://connections.example.com")
	pnaPre.Header.Set("Access-Control-Request-Method", "GET")
	pnaPre.Header.Set("Access-Control-Request-Private-Network", "true")
	rec = httptest.NewRecorder()
	handler.ServeHTTP(rec, pnaPre)
	if rec.Code != 400 {
		t.Fatalf("expected 400 for private-network preflight, got %d", rec.Code)
	}

	// Local wildcard CORS reflects Origin.
	localCfg, _ := settings.LoadFrom("", func(k string) (string, bool) {
		if k == "GCLOUD_PROJECT" {
			return "p", true
		}
		if k == "ALLOWED_HOSTS" {
			return `["*"]`, true
		}
		return "", false
	})
	localHandler := NewHandler(Dependencies{Cfg: localCfg})
	lr := httptest.NewRequest(http.MethodGet, "/healthz", nil)
	lr.Header.Set("Origin", "http://127.0.0.1:5173")
	rec = httptest.NewRecorder()
	localHandler.ServeHTTP(rec, lr)
	if rec.Header().Get("Access-Control-Allow-Origin") != "http://127.0.0.1:5173" {
		t.Fatalf("expected wildcard local CORS to reflect Origin, got %q", rec.Header().Get("Access-Control-Allow-Origin"))
	}

	// Authenticated session/browse/request-access validation.
	tok, _ := api.CreateSessionToken("owner@example.com", testSecret, 60)
	csrf := "csrf-token-value"
	authedPost := func(p, body string) *httptest.ResponseRecorder {
		r := httptest.NewRequest(http.MethodPost, p, strings.NewReader(body))
		r.AddCookie(&http.Cookie{Name: api.ProdSessionCookieName, Value: tok})
		r.AddCookie(&http.Cookie{Name: api.ProdCSRFCookieName, Value: csrf})
		r.Header.Set(api.CSRFHeaderName, csrf)
		w := httptest.NewRecorder()
		handler.ServeHTTP(w, r)
		return w
	}
	if w := authedPost("/api/session/get", `{"game_id":"g1"}`); w.Code != 422 {
		t.Fatalf("expected 422 for missing player_id on /session/get, got %d", w.Code)
	}
	if w := authedPost("/api/session/submit", `{"game_id":"g1","player_id":"../bad","entries":["A","B"]}`); w.Code != 422 {
		t.Fatalf("expected 422 for invalid player_id on /session/submit, got %d", w.Code)
	}
	if w := authedPost("/api/session/submit", `{"game_id":"g1","player_id":"spoof@example.com","entries":["A",null]}`); w.Code != 422 {
		t.Fatalf("expected 422 for null entry on /session/submit, got %d", w.Code)
	}
	if w := authedPost("/api/session/get", `{"game_id":"g1","player_id":"spoof@example.com"}`); w.Code != 200 {
		t.Fatalf("expected 200 on valid spoofed player_id, got %d %s", w.Code, w.Body.String())
	}
	if sessStore.lastPID != "owner@example.com" {
		t.Fatalf("expected authenticated player_id override, got %q", sessStore.lastPID)
	}

	reqTok, _ := api.CreateAccessRequestToken("new@example.com", "New", testSecret, 60)
	nullNoteBody, _ := json.Marshal(map[string]any{"request_token": reqTok, "note": nil})
	rec = httptest.NewRecorder()
	handler.ServeHTTP(rec, httptest.NewRequest(http.MethodPost, "/api/auth/request-access", bytes.NewReader(nullNoteBody)))
	if rec.Code != 422 {
		t.Fatalf("expected 422 for null note on /request-access, got %d", rec.Code)
	}

	br := httptest.NewRequest(http.MethodGet, "/api/game/browse?limit=", nil)
	br.AddCookie(&http.Cookie{Name: api.ProdSessionCookieName, Value: tok})
	rec = httptest.NewRecorder()
	handler.ServeHTTP(rec, br)
	if rec.Code != 422 {
		t.Fatalf("expected 422 for empty limit=, got %d", rec.Code)
	}
	longCursor := strings.Repeat(" ", 40) + "2026-01-01T00:00:00Z" + strings.Repeat(" ", 10)
	br = httptest.NewRequest(http.MethodGet, "/api/game/browse?cursor="+url.QueryEscape(longCursor), nil)
	br.AddCookie(&http.Cookie{Name: api.ProdSessionCookieName, Value: tok})
	rec = httptest.NewRecorder()
	handler.ServeHTTP(rec, br)
	if rec.Code != 422 {
		t.Fatalf("expected 422 for raw cursor > 64 chars, got %d", rec.Code)
	}

	// SSE emit clears write deadline and aborts before invoking model when FlushError fails.
	dw := &deadlineFlushWriter{
		ResponseRecorder: httptest.NewRecorder(),
		flushErr:         errors.New("broken pipe"),
	}
	sseReq := httptest.NewRequest(http.MethodPost, "/api/game/create", strings.NewReader(`{"player_id":"owner@example.com"}`))
	sseReq.AddCookie(&http.Cookie{Name: api.ProdSessionCookieName, Value: tok})
	sseReq.AddCookie(&http.Cookie{Name: api.ProdCSRFCookieName, Value: csrf})
	sseReq.Header.Set(api.CSRFHeaderName, csrf)
	handler.ServeHTTP(dw, sseReq)
	if len(dw.deadlines) < 2 || dw.deadlines[0].IsZero() || !dw.deadlines[len(dw.deadlines)-1].IsZero() {
		t.Fatalf("expected SSE write deadline to be set then cleared to zero, got %v", dw.deadlines)
	}
	if genCalled.Load() != 0 {
		t.Fatalf("expected generation to stop on initial flush error, got %d model calls", genCalled.Load())
	}
}
