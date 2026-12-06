#!/usr/bin/env python3
"""CLI entrypoint for the HomeStock receipt import skill (`plan` and `apply`)."""

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from homestock_ticket.applier import TicketApplier  # noqa: E402
from homestock_ticket.client import HomeStockClient  # noqa: E402
from homestock_ticket.constants import (  # noqa: E402
    DEFAULT_LOCATION,
    DEFAULT_MULTIPLIER,
    DEFAULT_THRESHOLD,
)
from homestock_ticket.models import (  # noqa: E402
    ApplyDecision,
    ApplyRequest,
    DuplicateTicketError,
    HomeStockApiError,
    InputValidationError,
    StorageError,
    TicketInput,
    TicketLine,
)
from homestock_ticket.planner import TicketPlanner  # noqa: E402
from homestock_ticket.storage import AliasStore, ProcessedTicketStore  # noqa: E402

DEFAULT_DATA_DIR = SCRIPT_DIR.parents[3] / "data"
ALIASES_FILENAME = "ticket_aliases.json"
PROCESSED_FILENAME = "processed_tickets.json"


def configure_logging() -> None:
    """Configures structured stderr logging without polluting stdout JSON."""
    logging.basicConfig(
        stream=sys.stderr,
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def load_json_input(input_path: str | None) -> dict[str, Any]:
    """Reads a JSON object from a file path or standard input.

    Args:
        input_path: Optional path to a JSON file, or None/`-` to read stdin.

    Returns:
        Parsed JSON dictionary.

    Raises:
        InputValidationError: When the input cannot be read or is not a JSON object.
    """
    try:
        raw_text = (
            sys.stdin.read()
            if not input_path or input_path == "-"
            else Path(input_path).read_text(encoding="utf-8")
        )
        data = json.loads(raw_text)
    except (OSError, json.JSONDecodeError) as exc:
        raise InputValidationError(f"Could not read JSON input: {exc}") from exc
    if not isinstance(data, dict):
        raise InputValidationError("Input payload must be a JSON object")
    return data


def parse_ticket_input(payload: dict[str, Any]) -> TicketInput:
    """Validates and converts a JSON dictionary into a `TicketInput`.

    Args:
        payload: Raw dictionary representing the extracted receipt.

    Returns:
        Validated `TicketInput` instance.

    Raises:
        InputValidationError: When required fields are missing or invalid.
    """
    raw_lines = payload.get("lines")
    if not isinstance(raw_lines, list) or not raw_lines:
        raise InputValidationError(
            "Receipt payload must include a non-empty 'lines' list"
        )
    lines = [_parse_ticket_line(item) for item in raw_lines]
    store = str(payload.get("store") or "unknown").strip()
    total = float(payload["total"]) if payload.get("total") is not None else None
    return TicketInput(
        store=store,
        lines=lines,
        receipt_id=payload.get("receipt_id"),
        date=payload.get("date"),
        total=total,
    )


def _parse_ticket_line(item: Any) -> TicketLine:
    if not isinstance(item, dict) or not item.get("raw_name"):
        raise InputValidationError("Each line must be an object with 'raw_name'")
    quantity = float(item.get("quantity", 1.0))
    if quantity <= 0:
        raise InputValidationError(f"Quantity must be positive for {item['raw_name']}")
    total_price = (
        float(item["total_price"]) if item.get("total_price") is not None else None
    )
    weight_kg = float(item["weight_kg"]) if item.get("weight_kg") is not None else None
    return TicketLine(
        raw_name=str(item["raw_name"]).strip(),
        quantity=quantity,
        total_price=total_price,
        weight_kg=weight_kg,
    )


def parse_apply_request(payload: dict[str, Any], force: bool) -> ApplyRequest:
    """Validates and converts a JSON dictionary into an `ApplyRequest`.

    Args:
        payload: Dictionary with `ticket` and `decisions` keys.
        force: Whether to override duplicate receipt protection.

    Returns:
        Validated `ApplyRequest` instance.

    Raises:
        InputValidationError: When `ticket` or `decisions` are malformed.
    """
    ticket_data = payload.get("ticket")
    raw_decisions = payload.get("decisions")
    if not isinstance(ticket_data, dict):
        raise InputValidationError("Apply payload must include a 'ticket' object")
    if not isinstance(raw_decisions, list):
        raise InputValidationError("Apply payload must include a 'decisions' list")
    ticket = parse_ticket_input(ticket_data)
    decisions = [_parse_decision(entry) for entry in raw_decisions]
    return ApplyRequest(ticket=ticket, decisions=decisions, force=force)


def _parse_decision(entry: Any) -> ApplyDecision:
    if (
        not isinstance(entry, dict)
        or not entry.get("raw_name")
        or not entry.get("action")
    ):
        raise InputValidationError("Each decision must include 'raw_name' and 'action'")
    return ApplyDecision(
        raw_name=str(entry["raw_name"]).strip(),
        action=str(entry["action"]).strip(),
        ean=entry.get("ean"),
        name=entry.get("name"),
        brand=entry.get("brand"),
        quantity=float(entry.get("quantity", 1.0)),
        multiplier=float(entry.get("multiplier", DEFAULT_MULTIPLIER)),
        location=str(entry.get("location") or DEFAULT_LOCATION),
        threshold=float(entry.get("threshold", DEFAULT_THRESHOLD)),
        remove_from_shopping_list=bool(entry.get("remove_from_shopping_list", False)),
        save_alias=bool(entry.get("save_alias", True)),
    )


def build_parser() -> argparse.ArgumentParser:
    """Builds the CLI argument parser for `plan` and `apply`.

    Returns:
        Configured `ArgumentParser`.
    """
    parser = argparse.ArgumentParser(description="HomeStock receipt import helper")
    parser.add_argument("--api-url", default=None, help="Override HomeStock API URL")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help="Directory storing ticket_aliases.json and processed_tickets.json",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    plan_cmd = sub.add_parser("plan", help="Classify lines in read-only mode")
    plan_cmd.add_argument(
        "--input", default=None, help="JSON file path (default stdin)"
    )
    apply_cmd = sub.add_parser("apply", help="Apply user-confirmed decisions")
    apply_cmd.add_argument(
        "--input", default=None, help="JSON file path (default stdin)"
    )
    apply_cmd.add_argument(
        "--force", action="store_true", help="Allow re-applying a processed receipt"
    )
    resolve_cmd = sub.add_parser(
        "resolve-ean",
        help="Check an EAN in inventory, HomeStock resolve, and OpenFoodFacts online",
    )
    resolve_cmd.add_argument("ean", help="Barcode digits to resolve")
    return parser


def resolve_ean_lookup(client: HomeStockClient, ean: str) -> dict[str, Any]:
    """Checks whether an EAN is tracked, in HomeStock, or on OpenFoodFacts online.

    Args:
        client: HomeStock HTTP client.
        ean: Barcode string read from a package or provided by the user.

    Returns:
        Dictionary describing inventory status and resolved product metadata.
    """
    cleaned = ean.strip()
    if not cleaned:
        raise InputValidationError("EAN must not be empty")
    client.check_health()
    inventory_match = next(
        (item for item in client.list_inventory() if item.ean == cleaned), None
    )
    local_product = client.resolve_ean(cleaned)
    off_product = (
        None if local_product is not None else client.lookup_openfoodfacts(cleaned)
    )
    return {
        "ean": cleaned,
        "in_inventory": inventory_match is not None,
        "inventory": (
            {
                "name": inventory_match.name,
                "brand": inventory_match.brand,
                "quantity": inventory_match.quantity,
                "location": inventory_match.location,
            }
            if inventory_match
            else None
        ),
        "homestock_product": local_product,
        "openfoodfacts_online": off_product,
    }


def run_cli(argv: list[str] | None = None) -> int:
    """Executes the CLI command and prints the resulting JSON to stdout.

    Args:
        argv: Optional list of CLI arguments (defaults to `sys.argv[1:]`).

    Returns:
        Process exit code (0 on success, non-zero on error).
    """
    configure_logging()
    args = build_parser().parse_args(argv)
    client = HomeStockClient(base_url=args.api_url)
    aliases = AliasStore(args.data_dir / ALIASES_FILENAME)
    processed = ProcessedTicketStore(args.data_dir / PROCESSED_FILENAME)
    try:
        output = _dispatch(args, client, aliases, processed)
    except (
        InputValidationError,
        DuplicateTicketError,
        HomeStockApiError,
        StorageError,
    ) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


def _dispatch(
    args: argparse.Namespace,
    client: HomeStockClient,
    aliases: AliasStore,
    processed: ProcessedTicketStore,
) -> dict[str, Any]:
    if args.command == "resolve-ean":
        return resolve_ean_lookup(client, args.ean)
    payload = load_json_input(args.input)
    if args.command == "plan":
        ticket = parse_ticket_input(payload)
        return TicketPlanner(client, aliases, processed).build_plan(ticket).to_dict()
    request = parse_apply_request(payload, force=args.force)
    return TicketApplier(client, aliases, processed).apply(request).to_dict()


if __name__ == "__main__":
    raise SystemExit(run_cli())
