from __future__ import annotations

import logging
import re
from datetime import UTC, datetime

from aiolimiter import AsyncLimiter
from google.api_core.exceptions import AlreadyExists
from google.cloud.firestore import AsyncClient as FireStoreAsyncClient
from google.cloud.firestore_v1.base_query import FieldFilter

logger = logging.getLogger(__name__)

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


def _utc_now_str() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def normalize_email(email: str) -> str:
    return email.strip().lower()


def is_valid_email(email: str) -> bool:
    normalized = normalize_email(email)
    return bool(
        normalized
        and len(normalized) <= 254
        and "/" not in normalized
        and _EMAIL_RE.match(normalized)
    )


def sanitize_note(note: str, max_length: int = 300) -> str:
    cleaned = _CONTROL_CHARS_RE.sub(" ", note or "").strip()
    return re.sub(r"\s+", " ", cleaned)[:max_length]


class AccessRequestManager:
    COLLECTION = "access_requests"

    def __init__(
        self,
        async_db_client: FireStoreAsyncClient | None,
        async_db_limiter: AsyncLimiter | None,
    ):
        self.async_db_client = async_db_client
        self.async_db_limiter = async_db_limiter

    def _doc_ref(self, email: str):
        return self.async_db_client.collection(self.COLLECTION).document(
            normalize_email(email)
        )

    async def get_request(self, email: str) -> dict | None:
        if self.async_db_client is None:
            return None
        normalized = normalize_email(email)
        if not normalized:
            return None
        doc_ref = self._doc_ref(normalized)
        if self.async_db_limiter is not None:
            async with self.async_db_limiter:
                doc = await doc_ref.get()
        else:
            doc = await doc_ref.get()
        if not doc.exists:
            return None
        return doc.to_dict() or None

    async def create_or_get_request(
        self, email: str, name: str, note: str
    ) -> tuple[dict, bool]:
        normalized = normalize_email(email)
        record = {
            "email": normalized,
            "name": sanitize_note(name, max_length=120),
            "note": sanitize_note(note, max_length=300),
            "status": "pending",
            "requested_at": _utc_now_str(),
            "reviewed_at": None,
            "reviewed_by": None,
        }
        if self.async_db_client is None:
            return record, True

        doc_ref = self._doc_ref(normalized)

        # First attempt atomic create() so concurrent identical requests cannot double-notify.
        if callable(getattr(doc_ref, "create", None)):
            try:
                if self.async_db_limiter is not None:
                    async with self.async_db_limiter:
                        await doc_ref.create(record)
                else:
                    await doc_ref.create(record)
                return record, True
            except AlreadyExists:
                existing = await self.get_request(normalized)
                if existing and existing.get("status") in ("pending", "denied"):
                    return existing, False
                # Previously approved (then later removed) user re-requesting access
                if self.async_db_limiter is not None:
                    async with self.async_db_limiter:
                        await doc_ref.set(record)
                else:
                    await doc_ref.set(record)
                return record, True

        existing = await self.get_request(normalized)
        if existing and existing.get("status") in ("pending", "denied"):
            return existing, False
        if self.async_db_limiter is not None:
            async with self.async_db_limiter:
                await doc_ref.set(record)
        else:
            await doc_ref.set(record)
        return record, True

    async def list_pending_requests(self, limit: int = 100) -> list[dict]:
        if self.async_db_client is None:
            return []
        query = (
            self.async_db_client.collection(self.COLLECTION)
            .where(filter=FieldFilter("status", "==", "pending"))
            .limit(limit)
        )
        results: list[dict] = []
        if self.async_db_limiter is not None:
            async with self.async_db_limiter:
                async for doc in query.stream():
                    data = doc.to_dict()
                    if data:
                        results.append(data)
        else:
            async for doc in query.stream():
                data = doc.to_dict()
                if data:
                    results.append(data)
        results.sort(key=lambda item: item.get("requested_at") or "", reverse=True)
        return results

    async def count_pending_requests(self) -> int:
        if self.async_db_client is None:
            return 0
        try:
            query = self.async_db_client.collection(self.COLLECTION).where(
                filter=FieldFilter("status", "==", "pending")
            )
            if callable(getattr(query, "count", None)):
                agg = query.count()
                if self.async_db_limiter is not None:
                    async with self.async_db_limiter:
                        results = await agg.get()
                else:
                    results = await agg.get()
                if results and results[0]:
                    return int(results[0][0].value)
                return 0
            pending = await self.list_pending_requests(limit=100)
            return len(pending)
        except Exception as e:  # noqa: BLE001 — best-effort pending count badge
            logger.warning(f"Failed to count pending access requests: {e!r}")
            return 0

    async def update_status(
        self, email: str, status: str, reviewed_by: str
    ) -> bool:
        if self.async_db_client is None:
            return False
        normalized = normalize_email(email)
        doc_ref = self._doc_ref(normalized)
        existing = await self.get_request(normalized)
        if not existing:
            return False
        update = {
            "status": status,
            "reviewed_at": _utc_now_str(),
            "reviewed_by": normalize_email(reviewed_by),
        }
        if self.async_db_limiter is not None:
            async with self.async_db_limiter:
                await doc_ref.set(update, merge=True)
        else:
            await doc_ref.set(update, merge=True)
        return True
