package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"log/slog"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"strings"
	"syscall"
	"time"

	"cloud.google.com/go/firestore"
	"github.com/walkernr/connections/backend-go/internal/api"
	"github.com/walkernr/connections/backend-go/internal/api/routers"
	"github.com/walkernr/connections/backend-go/internal/api/webapp"
	"github.com/walkernr/connections/backend-go/internal/generator"
	"github.com/walkernr/connections/backend-go/internal/schemas"
	"github.com/walkernr/connections/backend-go/internal/session"
	"github.com/walkernr/connections/backend-go/internal/settings"
	"golang.org/x/time/rate"
	"google.golang.org/api/iterator"
	"google.golang.org/genai"
)

func runHealthcheck() int {
	port := os.Getenv("PORT")
	if port == "" {
		port = "8000"
	}
	client := &http.Client{Timeout: 3 * time.Second}
	resp, err := client.Get(fmt.Sprintf("http://127.0.0.1:%s/healthz", port))
	if err != nil {
		return 1
	}
	defer resp.Body.Close()
	if resp.StatusCode == http.StatusOK {
		return 0
	}
	return 1
}

func resolveExamplesPath(cfg *settings.Settings) (string, error) {
	if cfg.ExamplesPath != "" {
		return cfg.ExamplesPath, nil
	}
	candidates := []string{}
	if dir := os.Getenv("EXAMPLES_DIR"); dir != "" {
		candidates = append(candidates,
			filepath.Join(dir, "examples.local.json"),
			filepath.Join(dir, "examples.json"),
		)
	}
	candidates = append(candidates,
		"/app/resources/examples.local.json",
		"/app/resources/examples.json",
		"backend/api/src/api/resources/examples.local.json",
		"backend/api/src/api/resources/examples.json",
		"../backend/api/src/api/resources/examples.local.json",
		"../backend/api/src/api/resources/examples.json",
	)
	for _, p := range candidates {
		if info, err := os.Stat(p); err == nil && !info.IsDir() {
			return p, nil
		}
	}
	return "", fmt.Errorf("could not locate examples.json (set EXAMPLES_PATH or EXAMPLES_DIR)")
}

func newRateLimiter(maxRate, periodSeconds int) *rate.Limiter {
	if maxRate < 1 {
		maxRate = 1
	}
	if periodSeconds < 1 {
		periodSeconds = 1
	}
	r := rate.Limit(float64(maxRate) / float64(periodSeconds))
	return rate.NewLimiter(r, maxRate)
}

func preloadRecentCategories(
	ctx context.Context,
	client *firestore.Client,
	limiter schemas.Limiter,
	queue *generator.RecentCategories,
) error {
	preloadCtx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	if err := schemas.WaitLimiter(preloadCtx, limiter); err != nil {
		return err
	}
	iter := client.Collection("games").OrderBy("timestamp", firestore.Desc).Limit(20).Documents(preloadCtx)
	defer iter.Stop()

	var docs []map[string]any
	for {
		snap, err := iter.Next()
		if errors.Is(err, iterator.Done) {
			break
		}
		if err != nil {
			return err
		}
		if data := snap.Data(); data != nil {
			docs = append(docs, data)
		}
	}
	for i := len(docs) - 1; i >= 0; i-- {
		doc := docs[i]
		if theme, ok := doc["theme"].(string); ok && theme != "" {
			continue
		}
		conns, _ := doc["true_connections"].([]any)
		for _, raw := range conns {
			cm, ok := raw.(map[string]any)
			if !ok {
				continue
			}
			desc, ok := cm["description"].(string)
			if !ok {
				continue
			}
			if cleaned := generator.SanitizePromptCategory(desc, 80); cleaned != "" {
				queue.Append(cleaned)
			}
		}
	}
	return nil
}

func main() {
	os.Exit(run())
}

func run() int {
	healthcheck := flag.Bool("healthcheck", false, "Run local /healthz probe and exit")
	host := flag.String("host", "0.0.0.0", "Listen host address")
	flag.Parse()

	if *healthcheck {
		return runHealthcheck()
	}

	cfg, err := settings.Load()
	if err != nil {
		slog.Error("Failed to load settings", "error", err)
		return 1
	}
	if err := webapp.ValidateRuntimeSecuritySettings(cfg); err != nil {
		slog.Error("Invalid runtime security configuration", "error", err)
		return 1
	}

	ctx := context.Background()
	slog.Info("Starting: Initializing Firestore and Vertex AI clients")

	genaiClient, err := genai.NewClient(ctx, &genai.ClientConfig{
		Backend:     genai.BackendVertexAI,
		Project:     cfg.GCloudProject,
		Location:    cfg.GCloudLocation,
		HTTPOptions: genai.HTTPOptions{RetryOptions: generator.BuildHTTPRetryOptions(cfg)},
	})
	if err != nil {
		slog.Error("Failed to initialize GenAI client", "error", err)
		return 1
	}

	dbName := cfg.DevFirebaseDB
	if strings.ToLower(strings.TrimSpace(cfg.DeploymentEnv)) != "local" {
		dbName = cfg.SatFirebaseDB
	}
	firestoreClient, err := firestore.NewClientWithDatabase(ctx, cfg.GCloudProject, dbName)
	if err != nil {
		slog.Error("Failed to initialize Firestore client", "error", err)
		return 1
	}
	defer func() {
		slog.Info("Shutting down: closing Firestore client")
		if closeErr := firestoreClient.Close(); closeErr != nil {
			slog.Warn("Error closing Firestore client", "error", closeErr)
		}
	}()

	modelLimiter := newRateLimiter(cfg.ModelAsyncRate, cfg.ModelAsyncPeriod)
	dbLimiter := newRateLimiter(cfg.DBAsyncRate, cfg.DBAsyncPeriod)
	authDBLimiter := newRateLimiter(max(20, cfg.DBAsyncRate/2), cfg.DBAsyncPeriod)

	allowlist := api.NewAllowlistManager(
		&api.FirestoreAllowlistStore{Client: firestoreClient, Limiter: authDBLimiter},
		cfg.AllowedUsers,
		cfg.AllowlistCacheTTLSeconds,
	)
	accessRequests := &api.AccessRequestManager{
		Store: &api.FirestoreAccessRequestStore{Client: firestoreClient, Limiter: authDBLimiter},
	}

	if api.IsAuthRequired(cfg) {
		allowed := allowlist.GetAllowedEmails(ctx, true)
		slog.Info("Loaded allowlisted users for access control", "count", len(allowed))
	}

	examplesPath, err := resolveExamplesPath(cfg)
	if err != nil {
		slog.Error("Failed to locate example games", "error", err)
		return 1
	}
	slog.Info("Loading example games", "path", examplesPath)
	examples, err := api.LoadExamples(examplesPath, cfg)
	if err != nil {
		slog.Error("Failed to load example games", "path", examplesPath, "error", err)
		return 1
	}
	slog.Info("Successfully loaded example games", "count", len(examples))

	seedVocab := generator.BuildSeedVocabulary(examples)
	slog.Info("Indexed unique seed words from example games", "count", len(seedVocab))

	recentCategories := generator.NewRecentCategories(cfg.TabooCategoryLimit)
	if err := preloadRecentCategories(ctx, firestoreClient, dbLimiter, recentCategories); err != nil {
		slog.Warn("Could not preload recent categories from Firestore (continuing with empty taboo list)", "error", err)
	} else {
		slog.Info("Loaded recent category descriptions from Firestore", "count", recentCategories.Len())
	}

	gameGen := &generator.GameGenerator{
		Store:            &generator.FirestoreStore{Client: firestoreClient, Limiter: dbLimiter},
		Model:            genaiClient.Models,
		ModelLimiter:     modelLimiter,
		Cfg:              cfg,
		Examples:         examples,
		SeedVocabulary:   seedVocab,
		RecentCategories: recentCategories,
	}
	sess := &session.Session{
		Store: &session.FirestoreStore{Client: firestoreClient, Limiter: dbLimiter, Cfg: cfg},
	}

	handler := webapp.NewHandler(webapp.Dependencies{
		Cfg:              cfg,
		Allowlist:        allowlist,
		AccessRequests:   accessRequests,
		AuthRateLimiter:  api.NewSlidingWindowRateLimiter(cfg.AuthRateLimitPerMinute, time.Minute, 10000),
		GameCreateLimit:  api.NewSlidingWindowRateLimiter(cfg.GameCreateRateLimitPerHour, time.Hour, 10000),
		ConcurrencyGuard: api.NewConcurrentUserGuard(1),
		GameStore:        &routers.FirestoreGameStore{Client: firestoreClient, Limiter: dbLimiter, Cfg: cfg},
		PlayerStore:      &routers.FirestorePlayerStore{Client: firestoreClient, Limiter: dbLimiter},
		GameGenerator:    gameGen,
		Session:          sess,
	})

	port := os.Getenv("PORT")
	if port == "" {
		port = "8000"
	}
	addr := *host + ":" + port
	server := &http.Server{
		Addr:              addr,
		Handler:           handler,
		ReadHeaderTimeout: 10 * time.Second,
		ReadTimeout:       30 * time.Second,
		// WriteTimeout is intentionally 0 to allow long-running puzzle generation SSE streams.
		IdleTimeout: 120 * time.Second,
	}

	errCh := make(chan error, 1)
	go func() {
		slog.Info("Starting server", "addr", addr, "backend", "go")
		if err := server.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
			errCh <- err
		}
		close(errCh)
	}()

	sigCh := make(chan os.Signal, 1)
	signal.Notify(sigCh, syscall.SIGINT, syscall.SIGTERM)

	select {
	case sig := <-sigCh:
		slog.Info("Shutting down", "signal", sig.String())
		shutdownCtx, cancel := context.WithTimeout(context.Background(), 9*time.Second)
		defer cancel()
		if err := server.Shutdown(shutdownCtx); err != nil {
			slog.Error("Graceful shutdown error", "error", err)
		}
	case err := <-errCh:
		if err != nil {
			slog.Error("Server exited with error", "error", err)
			return 1
		}
	}
	slog.Info("Application shutdown complete")
	return 0
}
