package webapp

import (
	"context"
	"crypto/sha256"
	"encoding/base64"
	"fmt"
	"io"
	"log/slog"
	"mime"
	"net/http"
	"os"
	"path"
	"path/filepath"
	"runtime/debug"
	"slices"
	"strconv"
	"strings"
	"time"

	"github.com/walkernr/connections/backend-go/internal/api"
	"github.com/walkernr/connections/backend-go/internal/api/routers"
	"github.com/walkernr/connections/backend-go/internal/generator"
	"github.com/walkernr/connections/backend-go/internal/schemas"
	"github.com/walkernr/connections/backend-go/internal/session"
	"github.com/walkernr/connections/backend-go/internal/settings"
	"golang.org/x/net/html"
)

var nonLocalEnvs = map[string]struct{}{
	"gcp":        {},
	"prod":       {},
	"production": {},
	"staging":    {},
}

func init() {
	// Ensure core static asset MIME types exist even in distroless images without /etc/mime.types.
	_ = mime.AddExtensionType(".html", "text/html; charset=utf-8")
	_ = mime.AddExtensionType(".js", "text/javascript; charset=utf-8")
	_ = mime.AddExtensionType(".mjs", "text/javascript; charset=utf-8")
	_ = mime.AddExtensionType(".css", "text/css; charset=utf-8")
	_ = mime.AddExtensionType(".svg", "image/svg+xml")
	_ = mime.AddExtensionType(".json", "application/json")
	_ = mime.AddExtensionType(".wasm", "application/wasm")
	_ = mime.AddExtensionType(".woff2", "font/woff2")
	_ = mime.AddExtensionType(".png", "image/png")
	_ = mime.AddExtensionType(".jpg", "image/jpeg")
	_ = mime.AddExtensionType(".jpeg", "image/jpeg")
	_ = mime.AddExtensionType(".gif", "image/gif")
	_ = mime.AddExtensionType(".avif", "image/avif")
	_ = mime.AddExtensionType(".ico", "image/x-icon")
	_ = mime.AddExtensionType(".webp", "image/webp")
	_ = mime.AddExtensionType(".woff", "font/woff")
	_ = mime.AddExtensionType(".ttf", "font/ttf")
	_ = mime.AddExtensionType(".otf", "font/otf")
	_ = mime.AddExtensionType(".txt", "text/plain; charset=utf-8")
	_ = mime.AddExtensionType(".xml", "application/xml")
	_ = mime.AddExtensionType(".webmanifest", "application/manifest+json")
	_ = mime.AddExtensionType(".map", "application/json")
}

func extractInlineScripts(r io.Reader) ([]string, error) {
	doc, err := html.Parse(r)
	if err != nil {
		return nil, err
	}
	var scripts []string
	var walk func(*html.Node)
	walk = func(n *html.Node) {
		if n.Type == html.ElementNode && strings.EqualFold(n.Data, "script") {
			hasSrc := false
			for _, attr := range n.Attr {
				if strings.EqualFold(attr.Key, "src") {
					hasSrc = true
					break
				}
			}
			if !hasSrc {
				var buf strings.Builder
				for c := n.FirstChild; c != nil; c = c.NextSibling {
					if c.Type == html.TextNode {
						buf.WriteString(c.Data)
					}
				}
				if buf.Len() > 0 {
					scripts = append(scripts, buf.String())
				}
			}
		}
		for c := n.FirstChild; c != nil; c = c.NextSibling {
			walk(c)
		}
	}
	walk(doc)
	return scripts, nil
}

// BuildCSPHeader constructs the strict Content-Security-Policy header including SHA-256 hashes
// for every inline <script> inside indexHTMLPath (matching Python's build_csp_header).
func BuildCSPHeader(indexHTMLPath string, secure bool) string {
	scriptSources := []string{"'self'", "https://accounts.google.com/gsi/client"}
	if indexHTMLPath != "" {
		if f, err := os.Open(indexHTMLPath); err == nil {
			defer f.Close()
			if scripts, parseErr := extractInlineScripts(f); parseErr == nil {
				for _, s := range scripts {
					sum := sha256.Sum256([]byte(s))
					scriptSources = append(scriptSources, "'sha256-"+base64.StdEncoding.EncodeToString(sum[:])+"'")
				}
			}
		}
	}
	directives := []string{
		"default-src 'self'",
		"script-src " + strings.Join(scriptSources, " "),
		"style-src 'self' 'unsafe-inline' https://accounts.google.com/gsi/style https://fonts.googleapis.com",
		"font-src 'self' https://fonts.gstatic.com",
		"img-src 'self' data: https://*.googleusercontent.com https://accounts.google.com",
		"frame-src https://accounts.google.com/gsi/",
		"connect-src 'self' https://accounts.google.com/gsi/",
		"object-src 'none'",
		"frame-ancestors 'none'",
		"base-uri 'self'",
		"form-action 'self'",
	}
	if secure {
		directives = append(directives, "upgrade-insecure-requests")
	}
	return strings.Join(directives, "; ")
}

// ValidateRuntimeSecuritySettings enforces fail-closed startup configuration.
func ValidateRuntimeSecuritySettings(cfg *settings.Settings) error {
	envName := strings.ToLower(strings.TrimSpace(cfg.DeploymentEnv))
	authReq := api.IsAuthRequired(cfg)
	secure := api.IsSecureCookieEnv(cfg)

	if _, isNonLocal := nonLocalEnvs[envName]; isNonLocal && !authReq {
		return fmt.Errorf("refusing to start with authentication disabled in DEPLOYMENT_ENV='%s'", cfg.DeploymentEnv)
	}
	if authReq {
		if cfg.GoogleOAuthClientID == "" {
			return fmt.Errorf("GOOGLE_OAUTH_CLIENT_ID must be set when authentication is required")
		}
		if len([]rune(cfg.SessionSecret.Value())) < 32 {
			return fmt.Errorf("SESSION_SECRET (at least 32 characters) must be set when authentication is required")
		}
		if len(cfg.AllowedHosts) == 0 {
			slog.Warn("ALLOWED_HOSTS is empty; CORS will deny all cross-origin requests (same-origin requests still work).")
		}
		for _, origin := range cfg.AllowedHosts {
			if strings.TrimSpace(origin) == "*" {
				return fmt.Errorf("ALLOWED_HOSTS must not contain wildcard '*' when credentials are enabled")
			}
			if secure && !strings.HasPrefix(strings.ToLower(origin), "https://") {
				return fmt.Errorf("ALLOWED_HOSTS origin '%s' must use https:// in secure deployments", origin)
			}
		}
	}
	return nil
}

// Dependencies holds the collaborators wired into the HTTP handler.
type Dependencies struct {
	Cfg              *settings.Settings
	Allowlist        *api.AllowlistManager
	AccessRequests   *api.AccessRequestManager
	AuthRateLimiter  *api.SlidingWindowRateLimiter
	GameCreateLimit  *api.SlidingWindowRateLimiter
	ConcurrencyGuard *api.ConcurrentUserGuard
	GameStore        routers.GameStore
	PlayerStore      routers.PlayerStore
	GameGenerator    *generator.GameGenerator
	Session          *session.Session
	VerifyGoogle     api.GoogleTokenVerifier
	SendWebhook      func(ctx context.Context, webhookURL, webhookToken, email, name, note, appURL string) bool
}

func applySecurityHeaders(h http.Header, reqPath, cspHeader string, secure bool) {
	if h.Get("X-Content-Type-Options") == "" {
		h.Set("X-Content-Type-Options", "nosniff")
	}
	if h.Get("X-Frame-Options") == "" {
		h.Set("X-Frame-Options", "DENY")
	}
	if h.Get("Referrer-Policy") == "" {
		h.Set("Referrer-Policy", "strict-origin-when-cross-origin")
	}
	if h.Get("Permissions-Policy") == "" {
		h.Set("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
	}
	if h.Get("Cross-Origin-Opener-Policy") == "" {
		h.Set("Cross-Origin-Opener-Policy", "same-origin-allow-popups")
	}
	if secure && h.Get("Strict-Transport-Security") == "" {
		h.Set("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
	}
	if h.Get("Content-Security-Policy") == "" {
		h.Set("Content-Security-Policy", cspHeader)
	}
	if strings.HasPrefix(reqPath, "/api/") && h.Get("Cache-Control") == "" {
		h.Set("Cache-Control", "no-store")
	}
}

type headerWriter struct {
	http.ResponseWriter
	reqPath     string
	cspHeader   string
	secure      bool
	statusCode  int
	wroteHeader bool
}

func (hw *headerWriter) WriteHeader(code int) {
	if !hw.wroteHeader {
		applySecurityHeaders(hw.Header(), hw.reqPath, hw.cspHeader, hw.secure)
		hw.statusCode = code
		hw.wroteHeader = true
	}
	hw.ResponseWriter.WriteHeader(code)
}

func (hw *headerWriter) Write(p []byte) (int, error) {
	if !hw.wroteHeader {
		hw.WriteHeader(http.StatusOK)
	}
	return hw.ResponseWriter.Write(p)
}

func (hw *headerWriter) Unwrap() http.ResponseWriter {
	return hw.ResponseWriter
}

// jsonErrorWriter translates ServeMux's plain-text 404/405 responses into FastAPI-style JSON
// while preserving headers such as Allow.
type jsonErrorWriter struct {
	http.ResponseWriter
	suppressBody bool
}

func (jw *jsonErrorWriter) WriteHeader(code int) {
	ct := jw.Header().Get("Content-Type")
	if (code == http.StatusNotFound || code == http.StatusMethodNotAllowed) &&
		strings.HasPrefix(ct, "text/plain") {
		jw.suppressBody = true
		jw.Header().Set("Content-Type", "application/json")
		jw.Header().Del("Content-Length")
		jw.ResponseWriter.WriteHeader(code)
		if code == http.StatusMethodNotAllowed {
			_, _ = jw.ResponseWriter.Write([]byte(`{"detail":"Method Not Allowed"}`))
		} else {
			_, _ = jw.ResponseWriter.Write([]byte(`{"detail":"Not Found"}`))
		}
		return
	}
	jw.ResponseWriter.WriteHeader(code)
}

func (jw *jsonErrorWriter) Write(p []byte) (int, error) {
	if jw.suppressBody {
		return len(p), nil
	}
	return jw.ResponseWriter.Write(p)
}

func (jw *jsonErrorWriter) Unwrap() http.ResponseWriter {
	return jw.ResponseWriter
}

func serveFileDirect(w http.ResponseWriter, r *http.Request, filePath, cacheControl string) {
	f, err := os.Open(filePath)
	if err != nil {
		api.WriteError(w, http.StatusNotFound, "Not Found")
		return
	}
	defer f.Close()
	info, err := f.Stat()
	if err != nil || info.IsDir() {
		api.WriteError(w, http.StatusNotFound, "Not Found")
		return
	}
	if cacheControl != "" {
		w.Header().Set("Cache-Control", cacheControl)
	}
	if ctype := mime.TypeByExtension(filepath.Ext(filePath)); ctype != "" {
		w.Header().Set("Content-Type", ctype)
	}
	http.ServeContent(w, r, info.Name(), info.ModTime(), f)
}

// NewHandler constructs the complete HTTP handler with CORS, body-size limits,
// security headers, panic recovery, /healthz, /api/* routes, and SPA static serving.
func NewHandler(d Dependencies) http.Handler {
	cfg := d.Cfg
	secure := api.IsSecureCookieEnv(cfg)

	var staticDir string
	var indexHTML string
	hasSPA := false
	if cfg.StaticDir != "" {
		if abs, err := filepath.Abs(cfg.StaticDir); err == nil {
			if resolved, err := filepath.EvalSymlinks(abs); err == nil {
				abs = resolved
			}
			candidateIndex := filepath.Join(abs, "index.html")
			if info, err := os.Stat(candidateIndex); err == nil && !info.IsDir() {
				staticDir = abs
				indexHTML = candidateIndex
				hasSPA = true
			}
		}
	}

	cspHeader := BuildCSPHeader(indexHTML, secure)
	maxBodyBytes := int64(cfg.MaxRequestBodyBytes)
	if maxBodyBytes <= 0 {
		maxBodyBytes = 65536
	}

	// Keep API and /healthz routes on a dedicated mux without a catch-all "/" so Go's ServeMux
	// natively produces 405 Method Not Allowed with an Allow header on wrong-method API calls.
	apiMux := http.NewServeMux()
	apiMux.HandleFunc("GET /healthz", func(w http.ResponseWriter, r *http.Request) {
		api.WriteJSON(w, http.StatusOK, map[string]string{"status": "ok"})
	})

	routers.RegisterAdmin(apiMux, routers.AdminDeps{
		Cfg:            cfg,
		Allowlist:      d.Allowlist,
		AccessRequests: d.AccessRequests,
	})
	routers.RegisterAuth(apiMux, routers.AuthDeps{
		Cfg:            cfg,
		Allowlist:      d.Allowlist,
		AccessRequests: d.AccessRequests,
		RateLimiter:    d.AuthRateLimiter,
		VerifyGoogle:   d.VerifyGoogle,
		SendWebhook:    d.SendWebhook,
	})
	routers.RegisterGame(apiMux, routers.GameDeps{
		Cfg:              cfg,
		Allowlist:        d.Allowlist,
		Store:            d.GameStore,
		Generator:        d.GameGenerator,
		CreateLimiter:    d.GameCreateLimit,
		ConcurrencyGuard: d.ConcurrencyGuard,
	})
	routers.RegisterPlayer(apiMux, routers.PlayerDeps{
		Cfg:       cfg,
		Allowlist: d.Allowlist,
		Store:     d.PlayerStore,
	})
	routers.RegisterSession(apiMux, routers.SessionDeps{
		Cfg:       cfg,
		Allowlist: d.Allowlist,
		Session:   d.Session,
	})

	var rootHandler http.Handler
	if hasSPA {
		slog.Info("Serving frontend static files", "dir", staticDir)
		rootPrefix := staticDir + string(filepath.Separator)
		rootHandler = http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			if r.Method != http.MethodGet && r.Method != http.MethodHead {
				w.Header().Set("Allow", "GET, HEAD")
				api.WriteError(w, http.StatusMethodNotAllowed, "Method Not Allowed")
				return
			}
			rawPath := r.URL.Path
			if rawPath == "/" {
				serveFileDirect(w, r, indexHTML, "no-cache")
				return
			}
			fullPath := strings.TrimPrefix(rawPath, "/")
			if fullPath == "api" || strings.HasPrefix(fullPath, "api/") {
				api.WriteError(w, http.StatusNotFound, "Not Found")
				return
			}
			if strings.ContainsRune(fullPath, 0) || strings.ContainsRune(fullPath, '\\') {
				api.WriteError(w, http.StatusBadRequest, "Invalid path")
				return
			}
			cleaned := strings.TrimPrefix(path.Clean("/"+fullPath), "/")
			if cleaned == "" || cleaned == "." {
				serveFileDirect(w, r, indexHTML, "no-cache")
				return
			}
			candidate := filepath.Join(staticDir, filepath.FromSlash(cleaned))
			absCandidate, err := filepath.Abs(candidate)
			if err != nil {
				api.WriteError(w, http.StatusBadRequest, "Invalid path")
				return
			}
			if resolved, symErr := filepath.EvalSymlinks(absCandidate); symErr == nil {
				absCandidate = resolved
			}
			if strings.HasPrefix(absCandidate, rootPrefix) {
				if info, statErr := os.Stat(absCandidate); statErr == nil && !info.IsDir() {
					if absCandidate == indexHTML {
						serveFileDirect(w, r, absCandidate, "no-cache")
						return
					}
					if strings.HasPrefix(cleaned, "_app/immutable/") {
						serveFileDirect(w, r, absCandidate, "public, max-age=31536000, immutable")
						return
					}
					serveFileDirect(w, r, absCandidate, "")
					return
				}
			}
			if cleaned == "_app" || strings.HasPrefix(cleaned, "_app/") || fullPath == "favicon.ico" {
				api.WriteError(w, http.StatusNotFound, "Not Found")
				return
			}
			serveFileDirect(w, r, indexHTML, "no-cache")
		})
	} else {
		rootMux := http.NewServeMux()
		rootMux.HandleFunc("GET /{$}", func(w http.ResponseWriter, r *http.Request) {
			api.WriteJSON(w, http.StatusOK, map[string]string{"message": "Welcome to the Connections API"})
		})
		rootHandler = rootMux
	}

	allowAllOrigins := slices.Contains(cfg.AllowedHosts, "*")
	allowedMethods := []string{"GET", "POST", "OPTIONS"}
	allowedHeaders := []string{"accept", "accept-language", "content-language", "content-type", "x-csrf-token"}
	canonicalAllowHeaders := "Accept, Accept-Language, Content-Language, Content-Type, X-CSRF-Token"

	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		start := time.Now()
		hw := &headerWriter{
			ResponseWriter: w,
			reqPath:        r.URL.Path,
			cspHeader:      cspHeader,
			secure:         secure,
			statusCode:     http.StatusOK,
		}
		defer func() {
			if rec := recover(); rec != nil {
				slog.Error("Unhandled panic",
					"path", schemas.SafeLogValue(r.URL.Path),
					"panic", rec,
					"stack", string(debug.Stack()),
				)
				if !hw.wroteHeader {
					api.WriteError(hw, http.StatusInternalServerError, "Internal server error.")
				}
			}
			if r.URL.Path != "/healthz" || hw.statusCode != http.StatusOK {
				slog.Info("HTTP request",
					"client", api.ExtractClientIP(r, cfg.ForwardedAllowIPs),
					"method", r.Method,
					"path", schemas.SafeLogValue(r.URL.Path),
					"status", hw.statusCode,
					"duration", time.Since(start).Round(time.Millisecond).String(),
				)
			}
		}()

		// CORS handling matching Starlette CORSMiddleware config.
		originVals := r.Header.Values("Origin")
		hasOrigin := len(originVals) > 0
		origin := ""
		if hasOrigin {
			origin = originVals[0]
		}
		originAllowed := hasOrigin && (allowAllOrigins || slices.Contains(cfg.AllowedHosts, origin))

		if hasOrigin && r.Method == http.MethodOptions && len(r.Header.Values("Access-Control-Request-Method")) > 0 {
			reqMethod := r.Header.Get("Access-Control-Request-Method")
			reqHeaderVals := r.Header.Values("Access-Control-Request-Headers")
			headersOK := true
			if len(reqHeaderVals) > 0 {
				for _, h := range strings.Split(strings.Join(reqHeaderVals, ","), ",") {
					if !slices.Contains(allowedHeaders, strings.ToLower(strings.TrimSpace(h))) {
						headersOK = false
						break
					}
				}
			}
			privateNetRequested := len(r.Header.Values("Access-Control-Request-Private-Network")) > 0

			hw.Header().Set("Vary", "Origin, Access-Control-Request-Method, Access-Control-Request-Headers, Access-Control-Request-Private-Network")
			hw.Header().Set("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
			hw.Header().Set("Access-Control-Max-Age", "600")
			hw.Header().Set("Access-Control-Allow-Headers", canonicalAllowHeaders)
			hw.Header().Set("Access-Control-Allow-Credentials", "true")

			var failures []string
			if originAllowed {
				hw.Header().Set("Access-Control-Allow-Origin", origin)
			} else {
				failures = append(failures, "origin")
			}
			if !slices.Contains(allowedMethods, reqMethod) {
				failures = append(failures, "method")
			}
			if !headersOK {
				failures = append(failures, "headers")
			}
			if privateNetRequested {
				failures = append(failures, "private-network")
			}
			if len(failures) > 0 {
				api.WriteError(hw, http.StatusBadRequest, "Disallowed CORS "+strings.Join(failures, ", "))
				return
			}
			hw.WriteHeader(http.StatusOK)
			return
		}

		// Match Starlette CORSMiddleware: emit Vary: Origin on all non-preflight responses.
		hw.Header().Add("Vary", "Origin")
		if originAllowed {
			hw.Header().Set("Access-Control-Allow-Origin", origin)
			hw.Header().Set("Access-Control-Allow-Credentials", "true")
		}

		// Request body limit on /api/* write methods.
		if strings.HasPrefix(r.URL.Path, "/api/") &&
			(r.Method == http.MethodPost || r.Method == http.MethodPut || r.Method == http.MethodPatch) {
			if cl := r.Header.Get("Content-Length"); cl != "" {
				n, err := strconv.ParseInt(strings.TrimSpace(cl), 10, 64)
				if err != nil || n < 0 {
					api.WriteError(hw, http.StatusBadRequest, "Invalid Content-Length header.")
					return
				}
				if n > maxBodyBytes {
					api.WriteError(hw, http.StatusRequestEntityTooLarge, "Request payload too large.")
					return
				}
			}
			r.Body = http.MaxBytesReader(hw, r.Body, maxBodyBytes)
		}

		jw := &jsonErrorWriter{ResponseWriter: hw}
		if r.URL.Path == "/healthz" || r.URL.Path == "/api" || strings.HasPrefix(r.URL.Path, "/api/") {
			apiMux.ServeHTTP(jw, r)
			return
		}
		rootHandler.ServeHTTP(jw, r)
	})
}
