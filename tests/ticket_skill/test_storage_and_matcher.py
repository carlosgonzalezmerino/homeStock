"""Unit tests for storage DAOs and ProductMatcher."""

from pathlib import Path

import pytest
from homestock_ticket.constants import (
    ACTION_IGNORE,
    ACTION_MAP,
    DEFAULT_LOCATION,
    FREEZER_LOCATION,
    STATUS_AMBIGUOUS,
    STATUS_IGNORED,
    STATUS_MATCHED,
    STATUS_NEW,
    WILDCARD_STORE,
)
from homestock_ticket.matcher import ProductMatcher
from homestock_ticket.models import (
    AliasRule,
    CatalogProduct,
    InventoryEntry,
    StorageError,
    TicketInput,
    TicketLine,
)
from homestock_ticket.storage import AliasStore, ProcessedTicketStore, normalize_key


def test_normalize_key_accents_and_punctuation_returns_clean_ascii() -> None:
    result = normalize_key("  Leche desnatada +Proteínas & calcio!!  ")
    assert result == "leche desnatada proteinas calcio"


def test_alias_store_upsert_and_find_prefers_store_over_wildcard(
    tmp_path: Path,
) -> None:
    path = tmp_path / "ticket_aliases.json"
    store = AliasStore(path)
    store.upsert(
        WILDCARD_STORE, "Leche", AliasRule(action=ACTION_MAP, ean="111", multiplier=1.0)
    )
    store.upsert(
        "mercadona", "Leche", AliasRule(action=ACTION_MAP, ean="222", multiplier=6.0)
    )
    store.save()

    reloaded = AliasStore(path)
    merc_rule = reloaded.find("Mercadona", "  LECHE  ")
    other_rule = reloaded.find("ahorramas", "Leche")

    assert (
        merc_rule is not None and merc_rule.ean == "222" and merc_rule.multiplier == 6.0
    )
    assert other_rule is not None and other_rule.ean == "111"


def test_alias_store_corrupted_json_raises_storage_error(tmp_path: Path) -> None:
    path = tmp_path / "ticket_aliases.json"
    path.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(StorageError):
        AliasStore(path)


def test_processed_ticket_store_fingerprint_uses_receipt_id_or_fallback(
    tmp_path: Path,
) -> None:
    store = ProcessedTicketStore(tmp_path / "processed.json")
    t1 = TicketInput(
        store="mercadona",
        receipt_id="30984101",
        date="2026-06-10",
        total=10.0,
        lines=[TicketLine("Guacamole", 1, 3.95)],
    )
    t2 = TicketInput(
        store="Mercadona",
        receipt_id="30984101",
        date="2026-06-11",
        total=99.0,
        lines=[TicketLine("Otro", 2, 5.0)],
    )
    assert store.build_fingerprint(t1) == store.build_fingerprint(t2)

    fp = store.build_fingerprint(t1)
    assert store.find(fp) is None
    store.record(t1, fp, {"applied": 1})

    reloaded = ProcessedTicketStore(tmp_path / "processed.json")
    saved = reloaded.find(fp)
    assert saved is not None
    assert saved["receipt_id"] == "30984101"
    assert saved["summary"] == {"applied": 1}


def test_aggregate_lines_duplicate_meat_trays_sums_quantity_and_price() -> None:
    matcher = ProductMatcher()
    lines = [
        TicketLine("Contramuslos de pollo", 1, 2.74, 0.5),
        TicketLine("Guacamole Hacendado", 1, 3.95),
        TicketLine("  contramuslos de pollo ", 1, 3.90, 0.7),
    ]
    result = matcher.aggregate_lines(lines)
    assert len(result) == 2
    assert result[0].quantity == 2.0
    assert result[0].total_price == 6.64
    assert result[0].weight_kg == 1.2


def test_aggregate_lines_loose_vs_pack_same_name_stays_separate() -> None:
    matcher = ProductMatcher()
    lines = [
        TicketLine("Leche semidesnatada Asturiana", 2, 2.34),
        TicketLine("Leche semidesnatada Asturiana", 1, 7.02),
    ]
    result = matcher.aggregate_lines(lines)
    assert len(result) == 2
    assert result[0].quantity == 2
    assert result[1].quantity == 1 and result[1].total_price == 7.02


def test_detect_brand_conflict_different_brand_forces_ambiguous(
    tmp_path: Path,
) -> None:
    matcher = ProductMatcher()
    aliases = AliasStore(tmp_path / "aliases.json")
    inventory = [
        InventoryEntry(
            ean="8480000070326",
            name="Caldo de verduras",
            brand="Hacendado",
            quantity=0.0,
            unit="units",
            location="pantry",
        )
    ]
    planned = matcher.classify_line(
        TicketLine("Caldo de verduras casero Gallina blanca", 2, 3.60),
        "mercadona",
        aliases,
        inventory,
        [],
        set(),
    )
    assert planned.status == STATUS_AMBIGUOUS
    assert "Conflicto de marca" in planned.reason


def test_detect_multipack_hint_canned_tuna_and_eggs_return_warning() -> None:
    matcher = ProductMatcher()
    tuna = TicketLine("Atún claro al natural Hacendado", 1, 4.20)
    eggs = TicketLine("Huevos medianos M", 1, 2.85)
    assert matcher.detect_multipack_hint(tuna) is not None
    assert matcher.detect_multipack_hint(eggs) is not None


def test_is_non_food_default_ignore_cleaning_vs_food_returns_expected() -> None:
    matcher = ProductMatcher()
    assert matcher.is_non_food_default_ignore("Limpiador Baños Bosque Verde") is True
    assert matcher.is_non_food_default_ignore("Coste de preparación") is True
    assert matcher.is_non_food_default_ignore("Desodorante roll-on Deliplus") is True
    assert matcher.is_non_food_default_ignore("Guacamole Hacendado") is False


def test_suggest_location_frozen_and_pantry_items_returns_expected() -> None:
    matcher = ProductMatcher()
    assert matcher.suggest_location("Gamba pelada ultracongelada") == FREEZER_LOCATION
    assert matcher.suggest_location("Contramuslos de pollo") == FREEZER_LOCATION
    assert matcher.suggest_location("Tomate triturado Hacendado") == DEFAULT_LOCATION


def test_detect_multipack_hint_expensive_beverage_returns_warning() -> None:
    matcher = ProductMatcher()
    milk = TicketLine("Leche desnatada +Proteínas & calcio Hacendado", 2, 16.20)
    soda = TicketLine("Refresco Coca-Cola Zero Zero", 1, 9.96)
    single_tea = TicketLine("Refresco té zero sabor limón Hacendado", 1, 1.00)

    assert matcher.detect_multipack_hint(milk) is not None
    assert matcher.detect_multipack_hint(soda) is not None
    assert matcher.detect_multipack_hint(single_tea) is None


def test_classify_line_uses_alias_with_multiplier_and_shopping_flag(
    tmp_path: Path, sample_inventory: list[InventoryEntry]
) -> None:
    aliases = AliasStore(tmp_path / "aliases.json")
    aliases.upsert(
        "mercadona",
        "Leche desnatada +Proteínas & calcio Hacendado",
        AliasRule(action=ACTION_MAP, ean="8480000106780", multiplier=6.0),
    )
    matcher = ProductMatcher()
    line = TicketLine("Leche desnatada +Proteínas & calcio Hacendado", 2, 16.20)

    planned = matcher.classify_line(
        line, "mercadona", aliases, sample_inventory, [], {"8480000106780"}
    )

    assert planned.status == STATUS_MATCHED
    assert planned.multiplier == 6.0
    assert planned.delta == 12.0
    assert planned.current_stock == 9.0
    assert planned.new_stock == 21.0
    assert planned.in_shopping_list is True


def test_classify_line_direct_match_and_multipack_ambiguity(
    tmp_path: Path, sample_inventory: list[InventoryEntry]
) -> None:
    aliases = AliasStore(tmp_path / "aliases.json")
    matcher = ProductMatcher()

    guac = matcher.classify_line(
        TicketLine("Guacamole Hacendado", 1, 3.95),
        "mercadona",
        aliases,
        sample_inventory,
        [],
        set(),
    )
    assert guac.status == STATUS_MATCHED
    assert guac.matched_ean == "8480000038524"
    assert guac.new_stock == 2.0

    # High price on soda should route to ambiguous for multiplier confirmation.
    coke = matcher.classify_line(
        TicketLine("Refresco Coca-Cola Zero Zero", 1, 9.96),
        "mercadona",
        aliases,
        sample_inventory,
        [],
        set(),
    )
    assert coke.status == STATUS_AMBIGUOUS
    assert coke.multipack_hint is not None
    assert coke.matched_ean == "5449000169327"


def test_classify_line_ignored_and_new_and_catalog_candidate(
    tmp_path: Path, sample_inventory: list[InventoryEntry]
) -> None:
    aliases = AliasStore(tmp_path / "aliases.json")
    aliases.upsert("mercadona", "Cubos de hielo", AliasRule(action=ACTION_IGNORE))
    matcher = ProductMatcher()

    ignored = matcher.classify_line(
        TicketLine("Cubos de hielo", 1, 1.15),
        "mercadona",
        aliases,
        sample_inventory,
        [],
        set(),
    )
    assert ignored.status == STATUS_IGNORED

    new_item = matcher.classify_line(
        TicketLine("Tsatsiki Hacendado", 1, 1.90),
        "mercadona",
        aliases,
        sample_inventory,
        [],
        set(),
    )
    assert new_item.status == STATUS_NEW
    assert new_item.location == DEFAULT_LOCATION

    from_catalog = matcher.classify_line(
        TicketLine("Hummus de garbanzos receta clasica", 1, 1.05),
        "mercadona",
        aliases,
        sample_inventory,
        [CatalogProduct("8480000999999", "Hummus de garbanzos clasico", "Hacendado")],
        set(),
    )
    assert from_catalog.status in (STATUS_MATCHED, STATUS_AMBIGUOUS)
    assert from_catalog.matched_ean == "8480000999999"
