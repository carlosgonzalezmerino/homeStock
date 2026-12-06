"""HTTP client for the HomeStock API using Python's standard library."""

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from homestock_ticket.constants import (
    API_URL_ENV_VAR,
    DEFAULT_API_URL,
    DEFAULT_TIMEOUT_SECONDS,
    DEFAULT_UNIT,
    HTTP_NOT_FOUND,
    OPENFOODFACTS_PRODUCT_URL,
    OPENFOODFACTS_TIMEOUT_SECONDS,
    REASON_PURCHASE,
    SOURCE_HEADER_NAME,
    SOURCE_TICKET,
)
from homestock_ticket.models import (
    CatalogProduct,
    HomeStockApiError,
    InventoryEntry,
    ShoppingItem,
)


class HomeStockClient:
    """Encapsulates all HTTP interactions with the HomeStock backend."""

    def __init__(
        self,
        base_url: str | None = None,
        timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        """Initializes the client pointing at a HomeStock instance.

        Args:
            base_url: Base URL of the API. Defaults to `HOMESTOCK_API_URL` or localhost.
            timeout_seconds: Socket timeout per HTTP request.
        """
        resolved = base_url or os.environ.get(API_URL_ENV_VAR) or DEFAULT_API_URL
        self._base_url = resolved.rstrip("/")
        self._timeout = timeout_seconds

    def check_health(self) -> None:
        """Verifies that the HomeStock API is reachable and healthy.

        Raises:
            HomeStockApiError: When the API cannot be reached or returns non-ok status.
        """
        payload = self._request("GET", "/api/health")
        if not isinstance(payload, dict) or payload.get("status") != "ok":
            raise HomeStockApiError("HomeStock health check returned unexpected body")

    def list_inventory(self) -> list[InventoryEntry]:
        """Fetches every tracked inventory row joined with its product.

        Returns:
            List of tracked inventory entries.

        Raises:
            HomeStockApiError: When the request fails.
        """
        rows = self._request("GET", "/api/inventory")
        return [self._parse_inventory_entry(row) for row in rows]

    def search_products(self, query: str) -> list[CatalogProduct]:
        """Searches the HomeStock catalogue by name or brand.

        Args:
            query: Search text to query.

        Returns:
            Matching catalogue products.

        Raises:
            HomeStockApiError: When the request fails.
        """
        trimmed = query.strip()
        if not trimmed:
            return []
        encoded = urllib.parse.urlencode({"q": trimmed})
        rows = self._request("GET", f"/api/products?{encoded}")
        return [self._parse_product(row) for row in rows]

    def list_shopping_list(self) -> list[ShoppingItem]:
        """Fetches the current manual shopping list lines.

        Returns:
            List of shopping list items.

        Raises:
            HomeStockApiError: When the request fails.
        """
        rows = self._request("GET", "/api/shopping-list")
        return [
            ShoppingItem(
                ean=row["ean"],
                name=row["name"],
                quantity=float(row["quantity"]),
                checked=bool(row["checked"]),
            )
            for row in rows
        ]

    def create_product(
        self, ean: str, name: str, brand: str | None = None
    ) -> CatalogProduct:
        """Creates a new catalogue product in HomeStock.

        Args:
            ean: Barcode or generated `CUSTOM-XXXXXXXX` code.
            name: Display name of the product.
            brand: Optional brand name.

        Returns:
            Created catalogue product.

        Raises:
            HomeStockApiError: When creation fails (e.g., 409 duplicate EAN).
        """
        body: dict[str, Any] = {"ean": ean, "name": name}
        if brand:
            body["brand"] = brand
        row = self._request("POST", "/api/products", body=body)
        return self._parse_product(row)

    def resolve_ean(self, ean: str) -> dict[str, Any] | None:
        """Resolves a barcode via HomeStock catalogue and local OpenFoodFacts.

        Args:
            ean: Barcode digits to look up.

        Returns:
            Product payload dictionary, or None when HomeStock returns 404.

        Raises:
            HomeStockApiError: When a non-404 error occurs.
        """
        encoded = urllib.parse.quote(ean.strip(), safe="")
        try:
            return self._request("GET", f"/api/resolve/{encoded}")
        except HomeStockApiError as exc:
            if exc.status_code == HTTP_NOT_FOUND:
                return None
            raise

    def patch_product(self, ean: str, fields: dict[str, Any]) -> dict[str, Any]:
        """Updates metadata or nutrition fields of an existing catalogue product.

        Args:
            ean: Product barcode.
            fields: Partial dict of fields for `PATCH /api/products/{ean}`.

        Returns:
            Updated product dictionary.

        Raises:
            HomeStockApiError: When the update fails.
        """
        encoded = urllib.parse.quote(ean.strip(), safe="")
        return self._request("PATCH", f"/api/products/{encoded}", body=fields)

    def lookup_openfoodfacts(self, ean: str) -> dict[str, Any] | None:
        """Queries the public OpenFoodFacts API as a fallback for an unknown EAN.

        Args:
            ean: Barcode digits to look up online.

        Returns:
            Normalized product dictionary compatible with `ProductCreate`, or None.
        """
        url = OPENFOODFACTS_PRODUCT_URL.format(ean=urllib.parse.quote(ean.strip()))
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        try:
            with urllib.request.urlopen(
                req, timeout=OPENFOODFACTS_TIMEOUT_SECONDS
            ) as r:
                payload = json.loads(r.read().decode("utf-8"))
        except (urllib.error.URLError, json.JSONDecodeError, TimeoutError):
            return None
        if payload.get("status") != 1 or not isinstance(payload.get("product"), dict):
            return None
        return self._extract_off_fields(ean.strip(), payload["product"])

    @staticmethod
    def _extract_off_fields(ean: str, product: dict[str, Any]) -> dict[str, Any]:
        nutriments = product.get("nutriments") or {}
        mapping = {
            "kcal_per_100g": "energy-kcal_100g",
            "fat_per_100g": "fat_100g",
            "saturated_fat_per_100g": "saturated-fat_100g",
            "carbs_per_100g": "carbohydrates_100g",
            "sugars_per_100g": "sugars_100g",
            "fiber_per_100g": "fiber_100g",
            "proteins_per_100g": "proteins_100g",
            "salt_per_100g": "salt_100g",
        }
        result: dict[str, Any] = {
            "ean": ean,
            "name": product.get("product_name") or ean,
            "brand": product.get("brands") or None,
            "quantity_desc": product.get("quantity") or None,
            "image_url": product.get("image_url") or None,
        }
        for target, source_key in mapping.items():
            if nutriments.get(source_key) is not None:
                result[target] = float(nutriments[source_key])
        return result

    def create_inventory(
        self, ean: str, quantity: float, location: str, threshold: float
    ) -> dict[str, Any]:
        """Starts tracking an existing catalogue product in inventory.

        Args:
            ean: Product code already present in the catalogue.
            quantity: Initial quantity to store.
            location: Storage location (`pantry` or `freezer`).
            threshold: Low-stock threshold.

        Returns:
            Stored inventory row dictionary.

        Raises:
            HomeStockApiError: When creation fails.
        """
        body = {
            "ean": ean,
            "quantity": quantity,
            "threshold": threshold,
            "unit": DEFAULT_UNIT,
            "location": location,
        }
        headers = {SOURCE_HEADER_NAME: SOURCE_TICKET}
        return self._request("POST", "/api/inventory", body=body, headers=headers)

    def patch_inventory_quantity(self, ean: str, new_quantity: float) -> dict[str, Any]:
        """Updates the quantity of a tracked product as a ticket purchase.

        Args:
            ean: Product code of the tracked item.
            new_quantity: Target absolute stock quantity after adding the purchase.

        Returns:
            Updated inventory row dictionary.

        Raises:
            HomeStockApiError: When the update fails.
        """
        body = {"quantity": new_quantity, "reason": REASON_PURCHASE}
        headers = {SOURCE_HEADER_NAME: SOURCE_TICKET}
        encoded_ean = urllib.parse.quote(ean, safe="")
        return self._request(
            "PATCH", f"/api/inventory/{encoded_ean}", body=body, headers=headers
        )

    def remove_shopping_item(self, ean: str) -> bool:
        """Removes a product from the manual shopping list if present.

        Args:
            ean: Product code to remove.

        Returns:
            True if removed, False if it was already absent (404).

        Raises:
            HomeStockApiError: When a non-404 error occurs.
        """
        encoded_ean = urllib.parse.quote(ean, safe="")
        try:
            self._request("DELETE", f"/api/shopping-list/{encoded_ean}")
            return True
        except HomeStockApiError as exc:
            if exc.status_code == HTTP_NOT_FOUND:
                return False
            raise

    def _request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        url = f"{self._base_url}{path}"
        request_headers = {"Accept": "application/json", **(headers or {})}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            request_headers["Content-Type"] = "application/json"
        req = urllib.request.Request(
            url, data=data, headers=request_headers, method=method
        )
        raw_text = self._execute_request(req, method, path)
        return json.loads(raw_text) if raw_text else None

    def _execute_request(
        self, req: urllib.request.Request, method: str, path: str
    ) -> str:
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as response:
                return response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise HomeStockApiError(
                f"{method} {path} failed with HTTP {exc.code}: {detail}",
                status_code=exc.code,
            ) from exc
        except urllib.error.URLError as exc:
            raise HomeStockApiError(
                f"{method} {path} connection error: {exc.reason}"
            ) from exc

    @staticmethod
    def _parse_inventory_entry(row: dict[str, Any]) -> InventoryEntry:
        inv = row["inventory"]
        prod = row["product"]
        return InventoryEntry(
            ean=prod["ean"],
            name=prod["name"],
            brand=prod.get("brand"),
            quantity=float(inv["quantity"]),
            unit=str(inv.get("unit") or DEFAULT_UNIT),
            location=inv.get("location"),
        )

    @staticmethod
    def _parse_product(row: dict[str, Any]) -> CatalogProduct:
        return CatalogProduct(
            ean=row["ean"],
            name=row["name"],
            brand=row.get("brand"),
        )
