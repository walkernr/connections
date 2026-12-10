"""Domain exceptions for schema database operations."""

from __future__ import annotations


class DatabaseError(RuntimeError):
    """Base error for Firestore persistence failures."""


class DocumentNotFoundError(DatabaseError):
    """Raised when a requested Firestore document does not exist."""


class DocumentValidationError(DatabaseError):
    """Raised when a persisted Firestore document fails schema validation."""
