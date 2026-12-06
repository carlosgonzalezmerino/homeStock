"""Domain dataclasses and custom exceptions for the receipt import skill."""

from dataclasses import asdict, dataclass, field
from typing import Any


class HomeStockApiError(RuntimeError):
    """Raised when a HomeStock HTTP API request fails."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        """Creates an API error with an optional HTTP status code.

        Args:
            message: Human-readable explanation of the failure.
            status_code: HTTP status code when the server replied.
        """
        super().__init__(message)
        self.status_code = status_code


class StorageError(RuntimeError):
    """Raised when reading or writing local JSON persistence files fails."""


class DuplicateTicketError(RuntimeError):
    """Raised when attempting to apply a receipt that was already applied."""


class InputValidationError(ValueError):
    """Raised when input JSON payloads violate expected schema constraints."""


@dataclass(frozen=True)
class TicketLine:
    """Single item line extracted from a receipt."""

    raw_name: str
    quantity: float = 1.0
    total_price: float | None = None
    weight_kg: float | None = None


@dataclass(frozen=True)
class TicketInput:
    """Normalized receipt data without personal information (PII)."""

    store: str
    lines: list[TicketLine]
    receipt_id: str | None = None
    date: str | None = None
    total: float | None = None


@dataclass(frozen=True)
class CatalogProduct:
    """Catalogue product metadata returned by HomeStock."""

    ean: str
    name: str
    brand: str | None = None


@dataclass(frozen=True)
class InventoryEntry:
    """Tracked inventory item joined with its catalogue product."""

    ean: str
    name: str
    brand: str | None
    quantity: float
    unit: str
    location: str | None


@dataclass(frozen=True)
class ShoppingItem:
    """Entry currently on the HomeStock manual shopping list."""

    ean: str
    name: str
    quantity: float
    checked: bool


@dataclass(frozen=True)
class AliasRule:
    """Learned mapping or ignore rule for a normalized receipt item name."""

    action: str
    ean: str | None = None
    multiplier: float = 1.0
    updated_at: str = ""


@dataclass(frozen=True)
class MatchCandidate:
    """Potential catalogue or inventory match presented for ambiguous lines."""

    ean: str
    name: str
    brand: str | None
    score: float
    tracked: bool
    current_stock: float | None = None
    location: str | None = None


@dataclass(frozen=True)
class PlannedItem:
    """Classification and stock preview for one aggregated receipt line."""

    raw_name: str
    normalized_key: str
    status: str
    ticket_quantity: float
    multiplier: float
    delta: float
    total_price: float | None
    matched_ean: str | None = None
    matched_name: str | None = None
    current_stock: float | None = None
    new_stock: float | None = None
    location: str | None = None
    in_shopping_list: bool = False
    multipack_hint: str | None = None
    candidates: list[MatchCandidate] = field(default_factory=list)
    reason: str = ""


@dataclass(frozen=True)
class TicketPlan:
    """Read-only preview produced by the `plan` command."""

    fingerprint: str
    duplicate_of: dict[str, Any] | None
    store: str
    items: list[PlannedItem]
    counts: dict[str, int]

    def to_dict(self) -> dict[str, Any]:
        """Serializes the plan to a JSON-compatible dictionary.

        Returns:
            Dictionary representation of the plan.
        """
        return asdict(self)


@dataclass(frozen=True)
class ApplyDecision:
    """User-confirmed action for a single receipt line."""

    raw_name: str
    action: str
    ean: str | None = None
    name: str | None = None
    brand: str | None = None
    quantity: float = 1.0
    multiplier: float = 1.0
    location: str = "pantry"
    threshold: float = 0.0
    remove_from_shopping_list: bool = False
    save_alias: bool = True


@dataclass(frozen=True)
class ApplyRequest:
    """Full confirmed payload for the `apply` command."""

    ticket: TicketInput
    decisions: list[ApplyDecision]
    force: bool = False


@dataclass(frozen=True)
class ApplyReport:
    """Outcome summary produced by the `apply` command."""

    fingerprint: str
    applied: list[dict[str, Any]]
    created: list[dict[str, Any]]
    removed_from_shopping_list: list[str]
    aliases_saved: int
    errors: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        """Serializes the report to a JSON-compatible dictionary.

        Returns:
            Dictionary representation of the report.
        """
        return asdict(self)
