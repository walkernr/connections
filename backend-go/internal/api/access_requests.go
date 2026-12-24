package api

import (
	"context"
	"errors"
	"log/slog"
	"regexp"
	"sort"
	"strings"

	"cloud.google.com/go/firestore"
	"cloud.google.com/go/firestore/apiv1/firestorepb"
	"github.com/walkernr/connections/backend-go/internal/schemas"
	"google.golang.org/api/iterator"
)

const accessRequestsCollection = "access_requests"

var (
	emailRe       = regexp.MustCompile(`^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$`)
	noteControlRe = regexp.MustCompile(`[\x00-\x1f\x7f]`)
)

// NormalizeEmail lowercases and trims an email address.
func NormalizeEmail(email string) string {
	return strings.ToLower(strings.TrimSpace(email))
}

// IsValidEmail verifies basic email shape, length <= 254, and absence of path separators.
func IsValidEmail(email string) bool {
	norm := NormalizeEmail(email)
	return len(norm) > 0 && len(norm) <= 254 && !strings.Contains(norm, "/") && emailRe.MatchString(norm)
}

// SanitizeNote strips control characters, collapses whitespace, and caps length in runes.
func SanitizeNote(note string, maxLength int) string {
	if maxLength <= 0 {
		maxLength = 300
	}
	cleaned := schemas.CollapseUnicodeSpaces(noteControlRe.ReplaceAllString(note, " "))
	runes := []rune(cleaned)
	if len(runes) > maxLength {
		return string(runes[:maxLength])
	}
	return cleaned
}

// AccessRequestStore abstracts Firestore persistence for AccessRequestManager.
type AccessRequestStore interface {
	GetRequest(ctx context.Context, email string) (map[string]any, error)
	CreateRequest(ctx context.Context, email string, record map[string]any) error
	SetRequest(ctx context.Context, email string, record map[string]any, merge bool) error
	ListPendingRequests(ctx context.Context, limit int) ([]map[string]any, error)
	CountPendingRequests(ctx context.Context) (int, error)
}

// FirestoreAccessRequestStore implements AccessRequestStore against Cloud Firestore.
type FirestoreAccessRequestStore struct {
	Client  *firestore.Client
	Limiter schemas.Limiter
}

func (s *FirestoreAccessRequestStore) GetRequest(ctx context.Context, email string) (map[string]any, error) {
	if err := schemas.WaitLimiter(ctx, s.Limiter); err != nil {
		return nil, err
	}
	snap, err := s.Client.Collection(accessRequestsCollection).Doc(email).Get(ctx)
	if err != nil {
		if errors.Is(schemas.MapFirestoreErr(err), schemas.ErrDocumentNotFound) {
			return nil, nil
		}
		return nil, err
	}
	if !snap.Exists() {
		return nil, nil
	}
	return snap.Data(), nil
}

func (s *FirestoreAccessRequestStore) CreateRequest(ctx context.Context, email string, record map[string]any) error {
	if err := schemas.WaitLimiter(ctx, s.Limiter); err != nil {
		return err
	}
	_, err := s.Client.Collection(accessRequestsCollection).Doc(email).Create(ctx, record)
	if err != nil && errors.Is(schemas.MapFirestoreErr(err), schemas.ErrAlreadyExists) {
		return schemas.ErrAlreadyExists
	}
	return err
}

func (s *FirestoreAccessRequestStore) SetRequest(ctx context.Context, email string, record map[string]any, merge bool) error {
	if err := schemas.WaitLimiter(ctx, s.Limiter); err != nil {
		return err
	}
	docRef := s.Client.Collection(accessRequestsCollection).Doc(email)
	if merge {
		_, err := docRef.Set(ctx, record, firestore.MergeAll)
		return err
	}
	_, err := docRef.Set(ctx, record)
	return err
}

func (s *FirestoreAccessRequestStore) ListPendingRequests(ctx context.Context, limit int) ([]map[string]any, error) {
	if err := schemas.WaitLimiter(ctx, s.Limiter); err != nil {
		return nil, err
	}
	iter := s.Client.Collection(accessRequestsCollection).
		Where("status", "==", "pending").
		Limit(limit).
		Documents(ctx)
	defer iter.Stop()

	var results []map[string]any
	for {
		snap, err := iter.Next()
		if errors.Is(err, iterator.Done) {
			break
		}
		if err != nil {
			return nil, err
		}
		if data := snap.Data(); data != nil {
			results = append(results, data)
		}
	}
	return results, nil
}

func (s *FirestoreAccessRequestStore) CountPendingRequests(ctx context.Context) (int, error) {
	if err := schemas.WaitLimiter(ctx, s.Limiter); err != nil {
		return 0, err
	}
	q := s.Client.Collection(accessRequestsCollection).Where("status", "==", "pending")
	agg := q.NewAggregationQuery().WithCount("count")
	res, err := agg.Get(ctx)
	if err != nil {
		return 0, err
	}
	raw, ok := res["count"]
	if !ok || raw == nil {
		return 0, nil
	}
	switch v := raw.(type) {
	case *firestorepb.Value:
		return int(v.GetIntegerValue()), nil
	case int64:
		return int(v), nil
	case int:
		return v, nil
	default:
		return 0, nil
	}
}

// AccessRequestManager manages user access-request records.
type AccessRequestManager struct {
	Store AccessRequestStore
}

// GetRequest fetches a single access request by email (nil if absent).
func (m *AccessRequestManager) GetRequest(ctx context.Context, email string) (map[string]any, error) {
	if m == nil || m.Store == nil {
		return nil, nil
	}
	norm := NormalizeEmail(email)
	if norm == "" {
		return nil, nil
	}
	return m.Store.GetRequest(ctx, norm)
}

// CreateOrGetRequest atomically inserts a new pending request or returns an existing pending/denied one.
func (m *AccessRequestManager) CreateOrGetRequest(ctx context.Context, email, name, note string) (map[string]any, bool, error) {
	norm := NormalizeEmail(email)
	record := map[string]any{
		"email":        norm,
		"name":         SanitizeNote(name, 120),
		"note":         SanitizeNote(note, 300),
		"status":       "pending",
		"requested_at": schemas.NowTimestamp(),
		"reviewed_at":  nil,
		"reviewed_by":  nil,
	}
	if m == nil || m.Store == nil {
		return record, true, nil
	}
	err := m.Store.CreateRequest(ctx, norm, record)
	if err == nil {
		return record, true, nil
	}
	if !errors.Is(err, schemas.ErrAlreadyExists) {
		return nil, false, err
	}
	existing, err := m.GetRequest(ctx, norm)
	if err != nil {
		return nil, false, err
	}
	if existing != nil {
		st, _ := existing["status"].(string)
		if st == "pending" || st == "denied" {
			return existing, false, nil
		}
	}
	// Previously approved (then removed) user re-requesting access.
	if err := m.Store.SetRequest(ctx, norm, record, false); err != nil {
		return nil, false, err
	}
	return record, true, nil
}

// ListPendingRequests returns pending access requests sorted newest-first by requested_at.
func (m *AccessRequestManager) ListPendingRequests(ctx context.Context, limit int) ([]map[string]any, error) {
	if m == nil || m.Store == nil {
		return []map[string]any{}, nil
	}
	if limit <= 0 {
		limit = 100
	}
	results, err := m.Store.ListPendingRequests(ctx, limit)
	if err != nil {
		return nil, err
	}
	sort.SliceStable(results, func(i, j int) bool {
		ti, _ := results[i]["requested_at"].(string)
		tj, _ := results[j]["requested_at"].(string)
		return ti > tj
	})
	return results, nil
}

// CountPendingRequests returns the best-effort count of pending access requests (0 on error).
func (m *AccessRequestManager) CountPendingRequests(ctx context.Context) int {
	if m == nil || m.Store == nil {
		return 0
	}
	count, err := m.Store.CountPendingRequests(ctx)
	if err != nil {
		slog.Warn("Failed to count pending access requests", "error", err)
		return 0
	}
	return count
}

// UpdateStatus marks an existing access request as approved or denied.
func (m *AccessRequestManager) UpdateStatus(ctx context.Context, email, statusStr, reviewedBy string) (bool, error) {
	if m == nil || m.Store == nil {
		return false, nil
	}
	norm := NormalizeEmail(email)
	existing, err := m.GetRequest(ctx, norm)
	if err != nil {
		return false, err
	}
	if existing == nil {
		return false, nil
	}
	update := map[string]any{
		"status":      statusStr,
		"reviewed_at": schemas.NowTimestamp(),
		"reviewed_by": NormalizeEmail(reviewedBy),
	}
	if err := m.Store.SetRequest(ctx, norm, update, true); err != nil {
		return false, err
	}
	return true, nil
}
