"""JSON persistence DAOs for learned aliases and processed receipts."""

import hashlib
import json
import os
import re
import tempfile
import unicodedata
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from homestock_ticket.constants import DEFAULT_MULTIPLIER, WILDCARD_STORE
from homestock_ticket.models import AliasRule, StorageError, TicketInput

NON_ALNUM_PATTERN = re.compile(r"[^a-z0-9]+")


def normalize_key(text: str) -> str:
    """Normalizes receipt or product text for deterministic lookup keys.

    Args:
        text: Raw product or receipt line description.

    Returns:
        Lowercase ASCII string with accents stripped and whitespace collapsed.
    """
    decomposed = unicodedata.normalize("NFKD", text.strip().lower())
    ascii_text = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return NON_ALNUM_PATTERN.sub(" ", ascii_text).strip()


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = (
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )
    tmp_path: Path | None = None
    try:
        fd, raw_name = tempfile.mkstemp(
            dir=path.parent, prefix=f".{path.name}.", suffix=".tmp"
        )
        tmp_path = Path(raw_name)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(serialized)
        os.replace(tmp_path, path)
    except OSError as exc:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise StorageError(f"Failed to save {path}: {exc}") from exc


def _read_json_file(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.exists():
        return default
    try:
        content = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise StorageError(f"Failed to read {path}: {exc}") from exc
    if not isinstance(content, dict):
        raise StorageError(f"Invalid JSON object in {path}")
    return content


class AliasStore:
    """DAO for learned `(store, normalized_name) -> AliasRule` mappings."""

    def __init__(self, path: Path) -> None:
        """Loads existing aliases from disk, or starts empty if absent.

        Args:
            path: Path to `ticket_aliases.json`.

        Raises:
            StorageError: When an existing file cannot be parsed.
        """
        self._path = path
        raw = _read_json_file(path, {"version": 1, "stores": {}})
        self._stores: dict[str, dict[str, dict[str, Any]]] = dict(raw.get("stores", {}))

    def find(self, store: str, raw_name: str) -> AliasRule | None:
        """Looks up an alias for the store first, then wildcard fallback.

        Args:
            store: Store identifier (e.g. `mercadona`).
            raw_name: Raw item description from the receipt.

        Returns:
            Matching `AliasRule`, or None if no alias exists.
        """
        key = normalize_key(raw_name)
        store_key = normalize_key(store) or WILDCARD_STORE
        entry = self._stores.get(store_key, {}).get(key)
        if entry is None:
            entry = self._stores.get(WILDCARD_STORE, {}).get(key)
        if entry is None:
            return None
        return AliasRule(
            action=str(entry["action"]),
            ean=entry.get("ean"),
            multiplier=float(entry.get("multiplier", DEFAULT_MULTIPLIER)),
            updated_at=str(entry.get("updated_at", "")),
        )

    def upsert(self, store: str, raw_name: str, rule: AliasRule) -> None:
        """Stores or replaces an alias rule in memory.

        Args:
            store: Store identifier.
            raw_name: Raw item description from the receipt.
            rule: Rule to persist on next `save()`.
        """
        key = normalize_key(raw_name)
        store_key = normalize_key(store) or WILDCARD_STORE
        if not key:
            return
        timestamp = rule.updated_at or datetime.now(UTC).isoformat(timespec="seconds")
        bucket = self._stores.setdefault(store_key, {})
        bucket[key] = {
            "action": rule.action,
            "ean": rule.ean,
            "multiplier": rule.multiplier,
            "updated_at": timestamp,
        }

    def save(self) -> None:
        """Persists all aliases atomically to disk.

        Raises:
            StorageError: When writing the file fails.
        """
        _write_json_atomic(self._path, {"version": 1, "stores": self._stores})


class ProcessedTicketStore:
    """DAO for tracking previously applied receipts to prevent duplicates."""

    def __init__(self, path: Path) -> None:
        """Loads processed ticket records from disk, or starts empty.

        Args:
            path: Path to `processed_tickets.json`.

        Raises:
            StorageError: When an existing file cannot be parsed.
        """
        self._path = path
        raw = _read_json_file(path, {"version": 1, "tickets": {}})
        self._tickets: dict[str, dict[str, Any]] = dict(raw.get("tickets", {}))

    @staticmethod
    def build_fingerprint(ticket: TicketInput) -> str:
        """Builds a deterministic fingerprint for a receipt without PII.

        Args:
            ticket: Normalized receipt input.

        Returns:
            Stable SHA-256 hex digest prefix identifying the receipt.
        """
        store_key = normalize_key(ticket.store) or "unknown"
        if ticket.receipt_id and ticket.receipt_id.strip():
            raw_id = f"{store_key}|id|{normalize_key(ticket.receipt_id)}"
        else:
            sorted_lines = sorted(
                f"{normalize_key(line.raw_name)}:{line.quantity}:{line.total_price}"
                for line in ticket.lines
            )
            raw_id = "|".join(
                [
                    store_key,
                    str(ticket.date or ""),
                    str(ticket.total or ""),
                    *sorted_lines,
                ]
            )
        return hashlib.sha256(raw_id.encode("utf-8")).hexdigest()[:16]

    def find(self, fingerprint: str) -> dict[str, Any] | None:
        """Returns the prior application record for a fingerprint, if any.

        Args:
            fingerprint: Receipt fingerprint built by `build_fingerprint`.

        Returns:
            Recorded metadata dictionary, or None if unseen.
        """
        return self._tickets.get(fingerprint)

    def record(
        self, ticket: TicketInput, fingerprint: str, summary: dict[str, Any]
    ) -> None:
        """Saves a processed receipt record atomically to disk.

        Args:
            ticket: Applied receipt input (only non-PII metadata is kept).
            fingerprint: Receipt fingerprint.
            summary: Counts summary of the applied changes.

        Raises:
            StorageError: When writing the file fails.
        """
        self._tickets[fingerprint] = {
            "store": normalize_key(ticket.store) or "unknown",
            "receipt_id": ticket.receipt_id,
            "date": ticket.date,
            "total": ticket.total,
            "applied_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "summary": summary,
        }
        _write_json_atomic(self._path, {"version": 1, "tickets": self._tickets})
