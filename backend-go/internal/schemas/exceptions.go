package schemas

import "errors"

var (
	// ErrDatabase is the base error for Firestore persistence failures.
	ErrDatabase = errors.New("database error")
	// ErrDocumentNotFound indicates a requested Firestore document does not exist.
	ErrDocumentNotFound = errors.New("document not found")
	// ErrDocumentValidation indicates a persisted Firestore document failed validation.
	ErrDocumentValidation = errors.New("document validation failed")
	// ErrAlreadyExists indicates an atomic document creation collided with an existing record.
	ErrAlreadyExists = errors.New("document already exists")
)
