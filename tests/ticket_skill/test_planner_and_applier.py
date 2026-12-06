"""Unit tests for TicketPlanner and TicketApplier (including ODD logging)."""

import logging
import re
from pathlib import Path

import pytest
from homestock_ticket.applier import TicketApplier, generate_custom_ean
from homestock_ticket.constants import (
    ACTION_CREATE,
    ACTION_IGNORE,
    ACTION_UPDATE,
    STATUS_AMBIGUOUS,
    STATUS_IGNORED,
    STATUS_MATCHED,
    STATUS_NEW,
)
from homestock_ticket.models import (
    ApplyDecision,
    ApplyRequest,
    DuplicateTicketError,
    InventoryEntry,
    ShoppingItem,
    TicketInput,
    TicketLine,
)
from homestock_ticket.planner import TicketPlanner
from homestock_ticket.storage import AliasStore, ProcessedTicketStore

from tests.ticket_skill.conftest import FakeHomeStockClient


def test_generate_custom_ean_matches_homestock_pattern() -> None:
    code = generate_custom_ean()
    assert re.match(r"^CUSTOM-[A-Z0-9]{8}$", code)


def test_build_plan_classifies_all_buckets_and_emits_logs(
    tmp_path: Path,
    sample_inventory: list[InventoryEntry],
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = FakeHomeStockClient(
        inventory=sample_inventory,
        shopping_list=[ShoppingItem("8480000038524", "Guacamole", 1.0, False)],
    )
    aliases = AliasStore(tmp_path / "aliases.json")
    processed = ProcessedTicketStore(tmp_path / "processed.json")
    planner = TicketPlanner(client, aliases, processed)

    ticket = TicketInput(
        store="mercadona",
        receipt_id="30984101",
        date="2026-06-10",
        total=25.0,
        lines=[
            TicketLine("Guacamole Hacendado", 1, 3.95),
            TicketLine("Leche desnatada +Proteínas & calcio Hacendado", 2, 16.20),
            TicketLine("Tsatsiki Hacendado", 1, 1.90),
            TicketLine("Limpiador Baños Bosque Verde", 1, 1.55),
        ],
    )

    with caplog.at_level(logging.INFO, logger="homestock.ticket"):
        plan = planner.build_plan(ticket)

    assert plan.duplicate_of is None
    assert plan.counts[STATUS_MATCHED] == 1
    assert plan.counts[STATUS_AMBIGUOUS] == 1
    assert plan.counts[STATUS_NEW] == 1
    assert plan.counts[STATUS_IGNORED] == 1
    assert plan.counts["shopping_list_hits"] == 1
    assert "plan_started" in caplog.text
    assert "plan_completed" in caplog.text
    # Ensure read-only: no files created and no client writes.
    assert not (tmp_path / "aliases.json").exists()
    assert not (tmp_path / "processed.json").exists()


def test_build_plan_detects_previously_processed_ticket(
    tmp_path: Path,
    sample_inventory: list[InventoryEntry],
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = FakeHomeStockClient(inventory=sample_inventory)
    aliases = AliasStore(tmp_path / "aliases.json")
    processed = ProcessedTicketStore(tmp_path / "processed.json")
    ticket = TicketInput(
        store="mercadona",
        receipt_id="30984101",
        lines=[TicketLine("Guacamole Hacendado", 1, 3.95)],
    )
    fp = processed.build_fingerprint(ticket)
    processed.record(ticket, fp, {"applied": 1})

    with caplog.at_level(logging.WARNING, logger="homestock.ticket"):
        plan = TicketPlanner(client, aliases, processed).build_plan(ticket)

    assert plan.duplicate_of is not None
    assert "duplicate_ticket_detected" in caplog.text


def test_apply_updates_creates_removes_list_and_learns_aliases(
    tmp_path: Path,
    sample_inventory: list[InventoryEntry],
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = FakeHomeStockClient(
        inventory=sample_inventory,
        shopping_list=[ShoppingItem("8480000106780", "Leche", 6.0, False)],
    )
    aliases = AliasStore(tmp_path / "aliases.json")
    processed = ProcessedTicketStore(tmp_path / "processed.json")
    applier = TicketApplier(
        client, aliases, processed, ean_generator=lambda: "CUSTOM-TEST1234"
    )
    ticket = TicketInput(
        store="mercadona",
        receipt_id="30984101",
        lines=[
            TicketLine("Leche desnatada +Proteínas & calcio Hacendado", 2, 16.20),
            TicketLine("Tsatsiki Hacendado", 1, 1.90),
            TicketLine("Limpiador Baños Bosque Verde", 1, 1.55),
        ],
    )
    request = ApplyRequest(
        ticket=ticket,
        decisions=[
            ApplyDecision(
                raw_name="Leche desnatada +Proteínas & calcio Hacendado",
                action=ACTION_UPDATE,
                ean="8480000106780",
                quantity=2,
                multiplier=6,
                remove_from_shopping_list=True,
                save_alias=True,
            ),
            ApplyDecision(
                raw_name="Tsatsiki Hacendado",
                action=ACTION_CREATE,
                name="Tsatsiki",
                brand="Hacendado",
                quantity=1,
                location="pantry",
                save_alias=True,
            ),
            ApplyDecision(
                raw_name="Limpiador Baños Bosque Verde",
                action=ACTION_IGNORE,
                save_alias=True,
            ),
        ],
    )

    with caplog.at_level(logging.INFO, logger="homestock.ticket"):
        report = applier.apply(request)

    assert report.errors == []
    assert len(report.applied) == 1
    assert report.applied[0]["new_quantity"] == 21.0
    assert len(report.created) == 1
    assert report.created[0]["ean"] == "CUSTOM-TEST1234"
    assert report.removed_from_shopping_list == ["8480000106780"]
    assert report.aliases_saved == 3
    assert "apply_completed" in caplog.text

    reloaded_aliases = AliasStore(tmp_path / "aliases.json")
    milk_rule = reloaded_aliases.find(
        "mercadona", "Leche desnatada +Proteínas & calcio Hacendado"
    )
    assert milk_rule is not None and milk_rule.multiplier == 6.0
    clean_rule = reloaded_aliases.find("mercadona", "Limpiador Baños Bosque Verde")
    assert clean_rule is not None and clean_rule.action == ACTION_IGNORE


def test_apply_duplicate_ticket_raises_without_force_and_succeeds_with_force(
    tmp_path: Path, sample_inventory: list[InventoryEntry]
) -> None:
    client = FakeHomeStockClient(inventory=sample_inventory)
    aliases = AliasStore(tmp_path / "aliases.json")
    processed = ProcessedTicketStore(tmp_path / "processed.json")
    applier = TicketApplier(client, aliases, processed)
    ticket = TicketInput(
        store="mercadona",
        receipt_id="DUP-1",
        lines=[TicketLine("Guacamole Hacendado", 1, 3.95)],
    )
    decision = ApplyDecision(
        raw_name="Guacamole Hacendado",
        action=ACTION_UPDATE,
        ean="8480000038524",
        quantity=1,
    )

    applier.apply(ApplyRequest(ticket=ticket, decisions=[decision], force=False))

    with pytest.raises(DuplicateTicketError):
        applier.apply(ApplyRequest(ticket=ticket, decisions=[decision], force=False))

    forced_report = applier.apply(
        ApplyRequest(ticket=ticket, decisions=[decision], force=True)
    )
    assert len(forced_report.applied) == 1
    assert forced_report.applied[0]["new_quantity"] == 3.0


def test_apply_partial_failure_records_error_and_continues_other_lines(
    tmp_path: Path,
    sample_inventory: list[InventoryEntry],
    caplog: pytest.LogCaptureFixture,
) -> None:
    client = FakeHomeStockClient(inventory=sample_inventory)
    client.failing_eans.add("8480000038524")
    aliases = AliasStore(tmp_path / "aliases.json")
    processed = ProcessedTicketStore(tmp_path / "processed.json")
    applier = TicketApplier(client, aliases, processed)

    ticket = TicketInput(
        store="mercadona",
        receipt_id="PARTIAL-1",
        lines=[
            TicketLine("Guacamole Hacendado", 1, 3.95),
            TicketLine("Contramuslos", 2, 6.64),
        ],
    )
    request = ApplyRequest(
        ticket=ticket,
        decisions=[
            ApplyDecision(
                raw_name="Guacamole Hacendado",
                action=ACTION_UPDATE,
                ean="8480000038524",
                quantity=1,
            ),
            ApplyDecision(
                raw_name="Contramuslos",
                action=ACTION_UPDATE,
                ean="CUSTOM-6X0CUKDG",
                quantity=2,
            ),
        ],
    )

    with caplog.at_level(logging.ERROR, logger="homestock.ticket"):
        report = applier.apply(request)

    assert len(report.errors) == 1
    assert report.errors[0]["raw_name"] == "Guacamole Hacendado"
    assert len(report.applied) == 1
    assert report.applied[0]["ean"] == "CUSTOM-6X0CUKDG"
    assert "line_failed" in caplog.text
