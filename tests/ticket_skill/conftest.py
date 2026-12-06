"""Shared fixtures and fake HomeStock API client for ticket skill tests."""

import sys
from pathlib import Path
from typing import Any

import pytest

SCRIPTS_DIR = (
    Path(__file__).resolve().parents[2]
    / ".agents"
    / "skills"
    / "homestock-ticket"
    / "scripts"
)
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from homestock_ticket.models import (  # noqa: E402
    CatalogProduct,
    HomeStockApiError,
    InventoryEntry,
    ShoppingItem,
)


class FakeHomeStockClient:
    """In-memory test double for `HomeStockClient`."""

    def __init__(
        self,
        inventory: list[InventoryEntry] | None = None,
        catalog: list[CatalogProduct] | None = None,
        shopping_list: list[ShoppingItem] | None = None,
    ) -> None:
        self.inventory: dict[str, InventoryEntry] = {
            item.ean: item for item in (inventory or [])
        }
        self.catalog: dict[str, CatalogProduct] = {
            prod.ean: prod for prod in (catalog or [])
        }
        self.shopping_list: dict[str, ShoppingItem] = {
            item.ean: item for item in (shopping_list or [])
        }
        self.failing_eans: set[str] = set()
        self.created_products: list[CatalogProduct] = []
        self.created_inventory: list[dict[str, Any]] = []
        self.patched_inventory: list[tuple[str, float]] = []
        self.removed_shopping: list[str] = []

    def check_health(self) -> None:
        return None

    def list_inventory(self) -> list[InventoryEntry]:
        return list(self.inventory.values())

    def search_products(self, query: str) -> list[CatalogProduct]:
        terms = [t for t in query.lower().split() if t]
        return [
            prod
            for prod in self.catalog.values()
            if any(t in prod.name.lower() for t in terms)
        ]

    def list_shopping_list(self) -> list[ShoppingItem]:
        return list(self.shopping_list.values())

    def create_product(
        self, ean: str, name: str, brand: str | None = None
    ) -> CatalogProduct:
        if ean in self.failing_eans:
            raise HomeStockApiError("Simulated product creation failure", 500)
        prod = CatalogProduct(ean=ean, name=name, brand=brand)
        self.catalog[ean] = prod
        self.created_products.append(prod)
        return prod

    def create_inventory(
        self, ean: str, quantity: float, location: str, threshold: float
    ) -> dict[str, Any]:
        if ean in self.failing_eans:
            raise HomeStockApiError("Simulated inventory creation failure", 422)
        entry = InventoryEntry(
            ean=ean,
            name=self.catalog.get(ean, CatalogProduct(ean, ean)).name,
            brand=None,
            quantity=quantity,
            unit="units",
            location=location,
        )
        self.inventory[ean] = entry
        row = {
            "ean": ean,
            "quantity": quantity,
            "location": location,
            "threshold": threshold,
        }
        self.created_inventory.append(row)
        return row

    def patch_inventory_quantity(self, ean: str, new_quantity: float) -> dict[str, Any]:
        if ean in self.failing_eans or ean not in self.inventory:
            raise HomeStockApiError("Simulated patch failure", 404)
        old = self.inventory[ean]
        self.inventory[ean] = InventoryEntry(
            ean=old.ean,
            name=old.name,
            brand=old.brand,
            quantity=new_quantity,
            unit=old.unit,
            location=old.location,
        )
        self.patched_inventory.append((ean, new_quantity))
        return {"ean": ean, "quantity": new_quantity}

    def remove_shopping_item(self, ean: str) -> bool:
        if ean in self.shopping_list:
            del self.shopping_list[ean]
            self.removed_shopping.append(ean)
            return True
        return False


@pytest.fixture
def sample_inventory() -> list[InventoryEntry]:
    """Provides representative pantry and freezer entries."""
    return [
        InventoryEntry(
            ean="8480000106780",
            name="Leche desnatada Proteínas y Calcio",
            brand="Hacendado",
            quantity=9.0,
            unit="units",
            location="pantry",
        ),
        InventoryEntry(
            ean="8480000038524",
            name="Guacamole",
            brand="Hacendado",
            quantity=1.0,
            unit="units",
            location="pantry",
        ),
        InventoryEntry(
            ean="CUSTOM-6X0CUKDG",
            name="Contramuslos",
            brand=None,
            quantity=0.0,
            unit="units",
            location="freezer",
        ),
        InventoryEntry(
            ean="5449000169327",
            name="Coca-Cola Zero Zero",
            brand="Coca-Cola",
            quantity=5.0,
            unit="units",
            location="pantry",
        ),
    ]
