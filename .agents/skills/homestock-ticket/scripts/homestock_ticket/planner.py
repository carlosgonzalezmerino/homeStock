"""Read-only receipt planning orchestration (`plan` phase)."""

import logging
import time

from homestock_ticket.client import HomeStockClient
from homestock_ticket.constants import (
    SEARCH_QUERY_MAX_TERMS,
    STATUS_AMBIGUOUS,
    STATUS_IGNORED,
    STATUS_MATCHED,
    STATUS_NEW,
)
from homestock_ticket.matcher import ProductMatcher, _significant_tokens
from homestock_ticket.models import (
    CatalogProduct,
    PlannedItem,
    TicketInput,
    TicketPlan,
)
from homestock_ticket.storage import AliasStore, ProcessedTicketStore

logger = logging.getLogger("homestock.ticket")


class TicketPlanner:
    """Produces a read-only preview of stock changes for a receipt."""

    def __init__(
        self,
        client: HomeStockClient,
        aliases: AliasStore,
        processed: ProcessedTicketStore,
        matcher: ProductMatcher | None = None,
    ) -> None:
        """Initializes the planner with its explicit collaborators.

        Args:
            client: HTTP client for HomeStock API reads.
            aliases: Learned alias store.
            processed: Processed receipt history store.
            matcher: Optional matcher override for testing.
        """
        self._client = client
        self._aliases = aliases
        self._processed = processed
        self._matcher = matcher or ProductMatcher()

    def build_plan(self, ticket: TicketInput) -> TicketPlan:
        """Classifies every receipt line without mutating any remote or local state.

        Args:
            ticket: Normalized receipt input without PII.

        Returns:
            Read-only `TicketPlan` ready to present to the user.

        Raises:
            HomeStockApiError: When HomeStock cannot be reached.
        """
        started = time.monotonic()
        aggregated = self._matcher.aggregate_lines(ticket.lines)
        logger.info(
            "plan_started store=%s raw_lines=%d aggregated_lines=%d",
            ticket.store,
            len(ticket.lines),
            len(aggregated),
        )
        self._client.check_health()
        inventory = self._client.list_inventory()
        shopping_eans = {item.ean for item in self._client.list_shopping_list()}
        fingerprint = self._processed.build_fingerprint(ticket)
        duplicate = self._find_duplicate(fingerprint)
        items = [
            self._plan_single(line, ticket.store, inventory, shopping_eans)
            for line in aggregated
        ]
        counts = self._count_items(items)
        self._log_plan_summary(counts, started)
        return TicketPlan(
            fingerprint=fingerprint,
            duplicate_of=duplicate,
            store=ticket.store,
            items=items,
            counts=counts,
        )

    def _find_duplicate(self, fingerprint: str) -> dict | None:
        duplicate = self._processed.find(fingerprint)
        if duplicate is not None:
            logger.warning(
                "duplicate_ticket_detected fingerprint=%s previous_applied_at=%s",
                fingerprint,
                duplicate.get("applied_at"),
            )
        return duplicate

    @staticmethod
    def _log_plan_summary(counts: dict[str, int], started: float) -> None:
        elapsed_ms = int((time.monotonic() - started) * 1000)
        logger.info(
            "plan_completed matched=%d ambiguous=%d new=%d ignored=%d "
            "shopping_list_hits=%d duration_ms=%d",
            counts[STATUS_MATCHED],
            counts[STATUS_AMBIGUOUS],
            counts[STATUS_NEW],
            counts[STATUS_IGNORED],
            counts["shopping_list_hits"],
            elapsed_ms,
        )

    def _plan_single(
        self,
        line: object,
        store: str,
        inventory: list,
        shopping_eans: set[str],
    ) -> PlannedItem:
        initial = self._matcher.classify_line(
            line, store, self._aliases, inventory, [], shopping_eans
        )
        if initial.status in (STATUS_MATCHED, STATUS_IGNORED):
            return initial
        extra = self._search_catalog_fallback(line.raw_name)
        if not extra:
            return initial
        return self._matcher.classify_line(
            line, store, self._aliases, inventory, extra, shopping_eans
        )

    def _search_catalog_fallback(self, raw_name: str) -> list[CatalogProduct]:
        tokens = sorted(_significant_tokens(raw_name), key=len, reverse=True)
        if not tokens:
            return []
        query = " ".join(tokens[:SEARCH_QUERY_MAX_TERMS])
        return self._client.search_products(query)

    @staticmethod
    def _count_items(items: list[PlannedItem]) -> dict[str, int]:
        return {
            STATUS_MATCHED: sum(1 for item in items if item.status == STATUS_MATCHED),
            STATUS_AMBIGUOUS: sum(
                1 for item in items if item.status == STATUS_AMBIGUOUS
            ),
            STATUS_NEW: sum(1 for item in items if item.status == STATUS_NEW),
            STATUS_IGNORED: sum(1 for item in items if item.status == STATUS_IGNORED),
            "shopping_list_hits": sum(1 for item in items if item.in_shopping_list),
        }
