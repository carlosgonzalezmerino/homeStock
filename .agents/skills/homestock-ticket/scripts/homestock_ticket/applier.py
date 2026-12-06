"""Confirmed receipt application and alias learning (`apply` phase)."""

import logging
import secrets
from collections.abc import Callable
from typing import Any

from homestock_ticket.client import HomeStockClient
from homestock_ticket.constants import (
    ACTION_CREATE,
    ACTION_IGNORE,
    ACTION_MAP,
    ACTION_UPDATE,
    CUSTOM_EAN_ALPHABET,
    CUSTOM_EAN_LENGTH,
    CUSTOM_EAN_PREFIX,
    DEFAULT_LOCATION,
    QUANTITY_DECIMALS,
    VALID_LOCATIONS,
)
from homestock_ticket.models import (
    AliasRule,
    ApplyDecision,
    ApplyReport,
    ApplyRequest,
    DuplicateTicketError,
    HomeStockApiError,
    InputValidationError,
    InventoryEntry,
)
from homestock_ticket.storage import AliasStore, ProcessedTicketStore

logger = logging.getLogger("homestock.ticket")


def generate_custom_ean() -> str:
    """Generates a HomeStock-compatible custom EAN (`CUSTOM-XXXXXXXX`).

    Returns:
        Random code matching `^CUSTOM-[A-Z0-9]{8}$`.
    """
    suffix = "".join(
        secrets.choice(CUSTOM_EAN_ALPHABET) for _ in range(CUSTOM_EAN_LENGTH)
    )
    return f"{CUSTOM_EAN_PREFIX}{suffix}"


class TicketApplier:
    """Applies user-confirmed receipt decisions to HomeStock and learns aliases."""

    def __init__(
        self,
        client: HomeStockClient,
        aliases: AliasStore,
        processed: ProcessedTicketStore,
        ean_generator: Callable[[], str] = generate_custom_ean,
    ) -> None:
        """Initializes the applier with its explicit collaborators.

        Args:
            client: HTTP client for HomeStock API writes.
            aliases: Learned alias store.
            processed: Processed receipt history store.
            ean_generator: Custom EAN generator (injectable for deterministic tests).
        """
        self._client = client
        self._aliases = aliases
        self._processed = processed
        self._ean_generator = ean_generator

    def apply(self, request: ApplyRequest) -> ApplyReport:
        """Executes confirmed stock updates, creations, list removals and alias saves.

        Args:
            request: User-confirmed decisions and receipt metadata.

        Returns:
            `ApplyReport` summarizing successes and any per-line failures.

        Raises:
            DuplicateTicketError: When already applied and `force` is False.
            HomeStockApiError: When the initial health/inventory read fails.
            StorageError: When persisting aliases or processed history fails.
        """
        fingerprint = self._processed.build_fingerprint(request.ticket)
        self._guard_duplicate(fingerprint, request.force)
        logger.info(
            "apply_started fingerprint=%s decision_count=%d force=%s",
            fingerprint,
            len(request.decisions),
            request.force,
        )
        self._client.check_health()
        inventory_by_ean = {item.ean: item for item in self._client.list_inventory()}
        return self._run_decisions(request, fingerprint, inventory_by_ean)

    def _guard_duplicate(self, fingerprint: str, force: bool) -> None:
        previous = self._processed.find(fingerprint)
        if previous is not None and not force:
            logger.warning("apply_rejected_duplicate fingerprint=%s", fingerprint)
            raise DuplicateTicketError(
                f"Receipt {fingerprint} already applied at {previous.get('applied_at')}"
            )

    def _run_decisions(
        self,
        request: ApplyRequest,
        fingerprint: str,
        inventory_by_ean: dict[str, InventoryEntry],
    ) -> ApplyReport:
        buckets: dict[str, list[Any]] = {
            "applied": [],
            "created": [],
            "removed": [],
            "errors": [],
        }
        aliases_saved = sum(
            self._process_decision(
                decision, request.ticket.store, inventory_by_ean, buckets
            )
            for decision in request.decisions
        )
        self._persist_run(request.ticket, fingerprint, buckets, aliases_saved)
        return ApplyReport(
            fingerprint=fingerprint,
            applied=buckets["applied"],
            created=buckets["created"],
            removed_from_shopping_list=buckets["removed"],
            aliases_saved=aliases_saved,
            errors=buckets["errors"],
        )

    def _persist_run(
        self,
        ticket: object,
        fingerprint: str,
        buckets: dict[str, list[Any]],
        aliases_saved: int,
    ) -> None:
        self._aliases.save()
        summary = {
            "applied": len(buckets["applied"]),
            "created": len(buckets["created"]),
            "removed_from_shopping_list": len(buckets["removed"]),
            "aliases_saved": aliases_saved,
            "errors": len(buckets["errors"]),
        }
        self._processed.record(ticket, fingerprint, summary)
        logger.info(
            "apply_completed applied=%d created=%d removed=%d "
            "aliases_saved=%d errors=%d",
            summary["applied"],
            summary["created"],
            summary["removed_from_shopping_list"],
            aliases_saved,
            summary["errors"],
        )

    def _process_decision(
        self,
        decision: ApplyDecision,
        store: str,
        inventory_by_ean: dict[str, InventoryEntry],
        buckets: dict[str, list[Any]],
    ) -> int:
        try:
            resolved_ean, removed_flag = self._apply_single(
                decision, inventory_by_ean, buckets
            )
            saved = self._maybe_record_alias(decision, store, resolved_ean)
        except (HomeStockApiError, InputValidationError) as exc:
            logger.error(
                "line_failed raw_name=%s action=%s error=%s",
                decision.raw_name,
                decision.action,
                str(exc),
            )
            buckets["errors"].append(
                {
                    "raw_name": decision.raw_name,
                    "action": decision.action,
                    "error": str(exc),
                }
            )
            return 0
        if resolved_ean is not None:
            logger.info(
                "line_applied action=%s ean=%s delta=%.2f removed_from_list=%s",
                decision.action,
                resolved_ean,
                round(decision.quantity * decision.multiplier, QUANTITY_DECIMALS),
                removed_flag,
            )
        return saved

    def _apply_single(
        self,
        decision: ApplyDecision,
        inventory_by_ean: dict[str, InventoryEntry],
        buckets: dict[str, list[Any]],
    ) -> tuple[str | None, bool]:
        resolved_ean = self._execute_action(
            decision, inventory_by_ean, buckets["applied"], buckets["created"]
        )
        removed_flag = self._maybe_remove_from_list(
            decision, resolved_ean, buckets["removed"]
        )
        return resolved_ean, removed_flag

    def _execute_action(
        self,
        decision: ApplyDecision,
        inventory_by_ean: dict[str, InventoryEntry],
        applied: list[dict[str, Any]],
        created: list[dict[str, Any]],
    ) -> str | None:
        if decision.action == ACTION_IGNORE:
            return None
        delta = round(decision.quantity * decision.multiplier, QUANTITY_DECIMALS)
        if delta <= 0:
            raise InputValidationError(
                f"Quantity delta must be > 0 for {decision.raw_name}"
            )
        if decision.action == ACTION_CREATE:
            return self._apply_create(decision, delta, inventory_by_ean, created)
        if decision.action == ACTION_UPDATE:
            return self._apply_update(decision, delta, inventory_by_ean, applied)
        raise InputValidationError(f"Unknown action: {decision.action}")

    def _apply_create(
        self,
        decision: ApplyDecision,
        delta: float,
        inventory_by_ean: dict[str, InventoryEntry],
        created: list[dict[str, Any]],
    ) -> str:
        name = (decision.name or decision.raw_name).strip()
        location = self._validate_location(decision.location)
        ean = decision.ean.strip() if decision.ean else self._ean_generator()
        self._client.create_product(ean=ean, name=name, brand=decision.brand)
        self._client.create_inventory(
            ean=ean, quantity=delta, location=location, threshold=decision.threshold
        )
        inventory_by_ean[ean] = InventoryEntry(
            ean=ean,
            name=name,
            brand=decision.brand,
            quantity=delta,
            unit="units",
            location=location,
        )
        created.append(
            {"ean": ean, "name": name, "quantity": delta, "location": location}
        )
        return ean

    def _apply_update(
        self,
        decision: ApplyDecision,
        delta: float,
        inventory_by_ean: dict[str, InventoryEntry],
        applied: list[dict[str, Any]],
    ) -> str:
        if not decision.ean:
            raise InputValidationError(f"Missing ean for update on {decision.raw_name}")
        ean = decision.ean.strip()
        existing = inventory_by_ean.get(ean)
        if existing is None:
            location = self._validate_location(decision.location)
            self._client.create_inventory(
                ean=ean, quantity=delta, location=location, threshold=decision.threshold
            )
            previous_qty, new_qty = 0.0, delta
        else:
            previous_qty = existing.quantity
            new_qty = round(previous_qty + delta, QUANTITY_DECIMALS)
            self._client.patch_inventory_quantity(ean=ean, new_quantity=new_qty)
            inventory_by_ean[ean] = InventoryEntry(
                ean=existing.ean,
                name=existing.name,
                brand=existing.brand,
                quantity=new_qty,
                unit=existing.unit,
                location=existing.location,
            )
        applied.append(
            {
                "ean": ean,
                "raw_name": decision.raw_name,
                "previous_quantity": previous_qty,
                "delta": delta,
                "new_quantity": new_qty,
            }
        )
        return ean

    def _maybe_remove_from_list(
        self, decision: ApplyDecision, ean: str | None, removed: list[str]
    ) -> bool:
        if not decision.remove_from_shopping_list or not ean:
            return False
        if self._client.remove_shopping_item(ean):
            removed.append(ean)
            return True
        return False

    def _maybe_record_alias(
        self, decision: ApplyDecision, store: str, ean: str | None
    ) -> int:
        if not decision.save_alias:
            return 0
        if decision.action == ACTION_IGNORE:
            self._aliases.upsert(
                store, decision.raw_name, AliasRule(action=ACTION_IGNORE)
            )
            return 1
        if ean:
            rule = AliasRule(action=ACTION_MAP, ean=ean, multiplier=decision.multiplier)
            self._aliases.upsert(store, decision.raw_name, rule)
            return 1
        return 0

    @staticmethod
    def _validate_location(location: str | None) -> str:
        resolved = location or DEFAULT_LOCATION
        if resolved not in VALID_LOCATIONS:
            raise InputValidationError(f"Invalid location: {resolved}")
        return resolved
