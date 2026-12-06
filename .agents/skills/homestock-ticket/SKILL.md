---
name: homestock-ticket
description: >-
  Use this skill when the user shares a supermarket receipt (photo, screenshot,
  or PDF from Mercadona, Ahorramas, or any grocery store) and wants to update
  their HomeStock pantry/freezer inventory, resolve ambiguous items, create
  missing products, or clear purchased items from the shopping list.
---

# HomeStock Receipt Import (`homestock-ticket`)

Imports supermarket receipts into HomeStock through a strict **two-stage
confirmation workflow** (`plan` first, then `apply` only after explicit user
approval). Never mutate inventory without showing the preview first.

Helper CLI: [scripts/ticket_cli.py](./scripts/ticket_cli.py)

## Rules

1. **Discard PII immediately.** Receipts often contain customer name, address,
   phone, email, and masked card numbers. Never include those fields in JSON
   payloads, logs, or saved files.
2. **Always run `plan` first.** Present the full proposal grouped into
   *Seguros*, *Dudosos*, *Nuevos*, and *Ignorados*, plus any matches on the
   shopping list.
3. **Resolve ambiguous and new items interactively (one-by-one when helpful).**
   Never guess silently. When the user prefers, walk through doubtful and new
   items one at a time with short numbered options.
4. **Ask for barcode / package photo for unknown products.** Before creating a
   `CUSTOM-XXXXXXXX` product for a packaged commercial item, ask the user for
   its EAN or a photo of the barcode + nutrition label:
   - Run `ticket_cli.py resolve-ean <EAN>` to check if it is **already tracked
     under another name**, resolved in HomeStock/local OpenFoodFacts, or found
     on public OpenFoodFacts online.
   - If the photo shows nutrition facts that are missing or wrong in HomeStock,
     enrich them via `PATCH /api/products/{ean}` after applying.
   - Only create `CUSTOM-XXXXXXXX` when the product genuinely has no barcode
     (loose produce, fresh meat trays) or the user explicitly chooses it.
5. **Distinguish "ignore forever" vs "skip today only".**
   - *Ignorar siempre* (`action: "ignore"`, `save_alias: true`): items never
     tracked (cleaning, hygiene, fees, salt, gum).
   - *Omitir solo hoy* (`action: "ignore"`, `save_alias: false`): items skipped
     today (e.g. user does not have the package at hand to scan its EAN yet) so
     future receipts ask again.
6. **Watch for multipacks and loose-vs-pack lines.** Confirm multipliers for
   milk (`×6`), sodas (`×12`), canned packs (`×6`), and eggs (`×12`). The
   planner keeps same-name lines separate when unit prices differ by ≥ 2×
   (e.g. loose milk bricks vs a 6-pack on the same receipt).
7. **Non-food items default to ignore.** Cleaning, hygiene, bags, and delivery
   fees are proposed under *Ignorados*, but the user can rescue any item.

---

## Phase 1 — Extract receipt lines (Vision / PDF)

Read the image or PDF shared by the user and construct a JSON object with this
schema (no PII). Verify that the sum of line `total_price` values matches the
receipt total.

```json
{
  "store": "mercadona",
  "receipt_id": "34753253",
  "date": "2026-11-25",
  "total": 202.88,
  "lines": [
    {
      "raw_name": "Leche desnatada +Proteínas & calcio",
      "quantity": 1,
      "total_price": 8.10,
      "weight_kg": null
    }
  ]
}
```

- `store`: lowercase store name (`mercadona`, `ahorramas`, etc.).
- `receipt_id`, `date`, `total`: optional if not visible on the receipt.
- Keep duplicate lines as they appear (the planner aggregates compatible lines
  automatically while separating loose items from packs).

---

## Phase 2 — Run read-only `plan` and resolve with the user

```bash
python3 /mnt/d/codeserver/config/workspace/homeStock/.agents/skills/homestock-ticket/scripts/ticket_cli.py plan --input /path/to/extracted.json
```

(Override API URL with `--api-url` or `HOMESTOCK_API_URL`; default is
`http://127.0.0.1:8100`.)

Inspect the JSON returned on `stdout`:

- If `duplicate_of` is non-null, warn the user immediately that this receipt
  was already applied on `duplicate_of.applied_at` and ask whether to abort or
  re-apply with `--force`.
- Present the 4 blocks (*Seguros*, *Dudosos*, *Nuevos*, *Ignorados*) and mark
  `[EN LISTA]` when `in_shopping_list` is true.
- When the user shares a barcode or package photo for a new/ambiguous product,
  run:

```bash
python3 /mnt/d/codeserver/config/workspace/homeStock/.agents/skills/homestock-ticket/scripts/ticket_cli.py resolve-ean 8410300349013
```

  - If `in_inventory` is true, map to that existing EAN instead of creating a
    duplicate!
  - If `homestock_product` is returned (from local OpenFoodFacts), use
    `action: "update"` with that EAN (the applier starts tracking it in
    inventory automatically).
  - If only `openfoodfacts_online` is returned, use `action: "create"` with
    that real EAN, name and brand, then patch `image_url`, `quantity_desc` and
    macros from `openfoodfacts_online` (or from the user's photo).
- Before running `apply`, present the final closed summary and get explicit
  confirmation (including whether to remove `[EN LISTA]` items from
  `/api/shopping-list`).

---

## Phase 3 — Apply confirmed decisions

```bash
python3 /mnt/d/codeserver/config/workspace/homeStock/.agents/skills/homestock-ticket/scripts/ticket_cli.py apply --input /path/to/confirmed.json
```

(Add `--force` only if the user explicitly approved re-applying a duplicate.)

## Verification after `apply`

Report to the user:
- Updated products (`applied`: previous → new stock),
- Newly created products (`created`: EAN, name, location) and any nutrition/photo
  enrichment patched via `PATCH /api/products/{ean}`,
- Items removed from the shopping list (`removed_from_shopping_list`),
- Number of learned aliases persisted (`aliases_saved`),
- Any item in `errors` (never hide failures; explain why it failed and how to
  retry or undo via `POST /api/movements/{id}/undo`).
