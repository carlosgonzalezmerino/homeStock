"""Unit tests for HomeStockClient HTTP interactions and ticket_cli."""

import io
import json
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import ticket_cli
from homestock_ticket.client import HomeStockClient
from homestock_ticket.constants import (
    REASON_PURCHASE,
    SOURCE_HEADER_NAME,
    SOURCE_TICKET,
)
from homestock_ticket.models import HomeStockApiError, InputValidationError


def _mock_response(payload: object) -> MagicMock:
    encoded = json.dumps(payload).encode("utf-8") if payload is not None else b""
    cm = MagicMock()
    cm.__enter__.return_value = cm
    cm.__exit__.return_value = None
    cm.read.return_value = encoded
    return cm


def test_client_patch_inventory_sends_ticket_source_and_purchase_reason() -> None:
    client = HomeStockClient(base_url="http://example.local:8100")
    captured: dict[str, object] = {}

    def fake_urlopen(req, timeout=10):
        captured["url"] = req.full_url
        captured["method"] = req.get_method()
        captured["headers"] = {k.lower(): v for k, v in req.header_items()}
        captured["body"] = json.loads(req.data.decode("utf-8"))
        return _mock_response({"ean": "8480000038524", "quantity": 3.0})

    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        result = client.patch_inventory_quantity("8480000038524", 3.0)

    assert result["quantity"] == 3.0
    assert captured["method"] == "PATCH"
    assert captured["headers"][SOURCE_HEADER_NAME.lower()] == SOURCE_TICKET
    assert captured["body"] == {"quantity": 3.0, "reason": REASON_PURCHASE}


def test_client_create_product_and_inventory_and_search() -> None:
    client = HomeStockClient(base_url="http://example.local:8100")

    def fake_urlopen(req, timeout=10):
        if req.get_method() == "POST" and req.full_url.endswith("/api/products"):
            return _mock_response(
                {"ean": "CUSTOM-12345678", "name": "Tsatsiki", "brand": "Hacendado"}
            )
        if req.get_method() == "POST" and req.full_url.endswith("/api/inventory"):
            headers = {k.lower(): v for k, v in req.header_items()}
            assert headers[SOURCE_HEADER_NAME.lower()] == SOURCE_TICKET
            return _mock_response({"ean": "CUSTOM-12345678", "quantity": 1.0})
        if "/api/products?q=" in req.full_url:
            return _mock_response(
                [{"ean": "111", "name": "Hummus", "brand": "Hacendado"}]
            )
        return _mock_response([])

    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        created = client.create_product("CUSTOM-12345678", "Tsatsiki", "Hacendado")
        inv = client.create_inventory("CUSTOM-12345678", 1.0, "pantry", 0.0)
        found = client.search_products("hummus")
        empty = client.search_products("   ")

    assert created.ean == "CUSTOM-12345678"
    assert inv["quantity"] == 1.0
    assert len(found) == 1 and found[0].ean == "111"
    assert empty == []


def test_client_remove_shopping_item_returns_false_on_404() -> None:
    client = HomeStockClient(base_url="http://example.local:8100")
    http_404 = urllib.error.HTTPError(
        url="http://example.local:8100/api/shopping-list/123",
        code=404,
        msg="Not Found",
        hdrs=None,
        fp=io.BytesIO(b'{"detail": "not found"}'),
    )
    with patch("urllib.request.urlopen", side_effect=http_404):
        assert client.remove_shopping_item("123") is False


def test_client_check_health_raises_on_connection_error() -> None:
    client = HomeStockClient(base_url="http://example.local:8100")
    with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("refused")):
        with pytest.raises(HomeStockApiError):
            client.check_health()


def test_parse_ticket_input_rejects_empty_lines() -> None:
    with pytest.raises(InputValidationError):
        ticket_cli.parse_ticket_input({"store": "mercadona", "lines": []})


def test_parse_ticket_input_rejects_non_positive_quantity() -> None:
    with pytest.raises(InputValidationError):
        ticket_cli.parse_ticket_input(
            {"store": "mercadona", "lines": [{"raw_name": "Leche", "quantity": 0}]}
        )


def test_run_cli_plan_outputs_valid_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    input_file = tmp_path / "ticket.json"
    input_file.write_text(
        json.dumps(
            {
                "store": "mercadona",
                "receipt_id": "CLI-1",
                "lines": [
                    {
                        "raw_name": "Guacamole Hacendado",
                        "quantity": 1,
                        "total_price": 3.95,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    def fake_urlopen(req, timeout=10):
        if req.full_url.endswith("/api/health"):
            return _mock_response({"status": "ok"})
        if req.full_url.endswith("/api/inventory"):
            return _mock_response(
                [
                    {
                        "inventory": {
                            "id": 1,
                            "ean": "8480000038524",
                            "quantity": 1.0,
                            "threshold": 0.0,
                            "unit": "units",
                            "location": "pantry",
                        },
                        "product": {
                            "ean": "8480000038524",
                            "name": "Guacamole",
                            "brand": "Hacendado",
                            "source": "manual",
                        },
                        "low": False,
                    }
                ]
            )
        return _mock_response([])

    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        exit_code = ticket_cli.run_cli(
            [
                "--api-url",
                "http://example.local:8100",
                "--data-dir",
                str(tmp_path),
                "plan",
                "--input",
                str(input_file),
            ]
        )

    assert exit_code == 0
    output = json.loads(capsys.readouterr().out)
    assert output["counts"]["matched"] == 1
    assert output["items"][0]["matched_ean"] == "8480000038524"


def test_run_cli_invalid_json_returns_nonzero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad_file = tmp_path / "bad.json"
    bad_file.write_text("{broken", encoding="utf-8")

    exit_code = ticket_cli.run_cli(
        ["--data-dir", str(tmp_path), "plan", "--input", str(bad_file)]
    )

    assert exit_code == 1
    assert "error" in capsys.readouterr().err


def test_run_cli_resolve_ean_falls_back_to_openfoodfacts_online(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def fake_urlopen(req, timeout=10):
        if req.full_url.endswith("/api/health"):
            return _mock_response({"status": "ok"})
        if req.full_url.endswith("/api/inventory"):
            return _mock_response([])
        if "/api/resolve/" in req.full_url:
            raise urllib.error.HTTPError(
                url=req.full_url,
                code=404,
                msg="Not Found",
                hdrs=None,
                fp=io.BytesIO(b'{"ean":"8410300349013"}'),
            )
        if "world.openfoodfacts.org" in req.full_url:
            return _mock_response(
                {
                    "status": 1,
                    "product": {
                        "product_name": "Caldo casero de verduras",
                        "brands": "Gallina Blanca",
                        "quantity": "1 l",
                        "image_url": "https://img.test/caldo.jpg",
                        "nutriments": {"energy-kcal_100g": 3.0},
                    },
                }
            )
        return _mock_response([])

    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        exit_code = ticket_cli.run_cli(
            [
                "--api-url",
                "http://example.local:8100",
                "--data-dir",
                str(tmp_path),
                "resolve-ean",
                "8410300349013",
            ]
        )

    assert exit_code == 0
    output = json.loads(capsys.readouterr().out)
    assert output["in_inventory"] is False
    assert output["homestock_product"] is None
    assert output["openfoodfacts_online"]["name"] == "Caldo casero de verduras"
    assert output["openfoodfacts_online"]["kcal_per_100g"] == 3.0


def test_client_patch_product_sends_partial_fields() -> None:
    client = HomeStockClient(base_url="http://example.local:8100")
    with patch(
        "urllib.request.urlopen",
        return_value=_mock_response({"ean": "123", "kcal_per_100g": 240.0}),
    ):
        updated = client.patch_product("123", {"kcal_per_100g": 240.0})
    assert updated["kcal_per_100g"] == 240.0
