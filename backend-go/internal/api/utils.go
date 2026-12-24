package api

import (
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"net/http"
	"os"

	"github.com/walkernr/connections/backend-go/internal/schemas"
	"github.com/walkernr/connections/backend-go/internal/settings"
)

// LoadExamples loads and validates native or NYT-format puzzle examples from path.
func LoadExamples(path string, cfg *settings.Settings) ([]*schemas.Game, error) {
	raw, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	var rawItems []json.RawMessage
	if err := json.Unmarshal(raw, &rawItems); err != nil {
		return nil, err
	}
	if rawItems == nil {
		return nil, fmt.Errorf("examples JSON must be an array")
	}
	validated := make([]*schemas.Game, 0, len(rawItems))
	for idx, rawItem := range rawItems {
		var item map[string]any
		if err := json.Unmarshal(rawItem, &item); err != nil || item == nil {
			continue
		}
		game, err := schemas.GameFromExample(item, idx, cfg)
		if err != nil {
			return nil, fmt.Errorf("example %d: %w", idx, err)
		}
		if game != nil {
			validated = append(validated, game)
		}
	}
	return validated, nil
}

// WriteJSON encodes payload with UTF-8 JSON content type and HTTP status code.
func WriteJSON(w http.ResponseWriter, statusCode int, payload any) {
	data, err := json.Marshal(payload)
	if err != nil {
		slog.Error("Failed to marshal JSON response", "error", err)
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusInternalServerError)
		_, _ = w.Write([]byte(`{"detail":"Internal server error."}`))
		return
	}
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(statusCode)
	_, _ = w.Write(data)
}

// WriteError writes a FastAPI-compatible {"detail": "..."} JSON error payload.
func WriteError(w http.ResponseWriter, statusCode int, detail string) {
	WriteJSON(w, statusCode, map[string]string{"detail": detail})
}

// WriteDomainError maps schemas domain errors to HTTP 404/503/500 responses.
func WriteDomainError(w http.ResponseWriter, r *http.Request, err error) {
	switch {
	case errors.Is(err, schemas.ErrDocumentNotFound):
		WriteError(w, http.StatusNotFound, "Resource not found.")
	case errors.Is(err, schemas.ErrDocumentValidation), errors.Is(err, schemas.ErrDatabase):
		slog.Error("Database error", "path", schemas.SafeLogValue(r.URL.Path), "error", err)
		WriteError(w, http.StatusServiceUnavailable, "Temporary database error. Please try again.")
	default:
		slog.Error("Unhandled error", "path", schemas.SafeLogValue(r.URL.Path), "error", err)
		WriteError(w, http.StatusInternalServerError, "Internal server error.")
	}
}

// DecodeJSON reads and decodes a single JSON object from r.Body, mapping oversized bodies to 413.
func DecodeJSON(w http.ResponseWriter, r *http.Request, dst any) bool {
	if r.Body == nil {
		WriteError(w, http.StatusUnprocessableEntity, "Request body is required.")
		return false
	}
	body, err := io.ReadAll(r.Body)
	if err != nil {
		var maxErr *http.MaxBytesError
		if errors.As(err, &maxErr) {
			WriteError(w, http.StatusRequestEntityTooLarge, "Request payload too large.")
			return false
		}
		WriteError(w, http.StatusBadRequest, "Failed to read request body.")
		return false
	}
	if len(body) == 0 {
		WriteError(w, http.StatusUnprocessableEntity, "Request body is required.")
		return false
	}
	if err := json.Unmarshal(body, dst); err != nil {
		WriteError(w, http.StatusUnprocessableEntity, "Invalid JSON request body.")
		return false
	}
	return true
}
