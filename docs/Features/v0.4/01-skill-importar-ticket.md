# Spec 01 · Skill global `homestock-ticket` (importación de tickets)

**Cubre:** U-07 (v1 mediante skill de agente contra la API existente de `homeStock`)
**Estado:** implementada y verificada (2026-12-06). Ver [Verificación](#verificación-2026-12-06).
**Toca la BD:** no (persiste alias y registro de tickets en `homeStock/data/*.json`)
**Depende de:** API v0.3 (`GET/POST/PATCH /api/inventory`, `GET/POST /api/products`, `GET/DELETE /api/shopping-list`, cabecera `X-HomeStock-Source: ticket`).

---

## El problema

Registrar una compra grande (25–50 productos) escaneando uno a uno introduce demasiada fricción. Los tickets digitales o en papel (Mercadona, Ahorramás u otros supermercados) ya contienen la lista completa de artículos y cantidades, pero con varios retos reales observados en tickets propios (`data/tickets/Receipt-30984101.pdf`):

1. **Sin EAN en el ticket:** aparecen descripciones textuales del súper, no códigos de barras.
2. **Multipacks:** una línea como `Leche desnatada +Proteínas × 2 (16,20 €)` corresponde a 2 packs de 6 bricks (`+12`), mientras el inventario cuenta unidades sueltas.
3. **Líneas repetidas:** carne/pescado a peso aparece en varias líneas del mismo producto (ej. dos bandejas de contramuslos) que deben sumarse sobre un único producto.
4. **Ruido no alimentario:** gastos de preparación, bolsas, limpieza e higiene (Bosque Verde, Deliplus, Ausonia…) no se siguen en `homeStock` y deben ignorarse por defecto.
5. **PII en el ticket:** los pedidos online incluyen nombre, dirección, teléfono, email y últimos dígitos de tarjeta que nunca deben persistirse ni loguearse.

---

## La idea y el flujo de usuario

Una skill global llamada `homestock-ticket`, versionada en el repositorio en `homeStock/.agents/skills/homestock-ticket/` y expuesta globalmente mediante `~/.gemini/config/skills.json` para poder invocarla desde cualquier conversación.

Funciona en **tres fases estrictas** (nunca modifica stock sin confirmación previa):

1. **Extracción (visión del agente):** el usuario pasa una foto, captura o PDF. El agente extrae únicamente `store`, `receipt_id` (opcional), `date`, `total` y las líneas (`raw_name`, `quantity`, `unit_price`, `total_price`, `weight_kg`), descartando cualquier dato personal (PII).
2. **Propuesta (`plan`, solo lectura):** un script determinista en Python consulta `homeStock` + `data/ticket_aliases.json` + `data/processed_tickets.json` y clasifica cada línea en cuatro bloques:
   - **`matched` (seguros):** match por alias guardado o coincidencia exacta con inventario/catálogo, mostrando `stock actual → stock nuevo` y multiplicador aplicado.
   - **`ambiguous` (dudosos):** candidatos parecidos en inventario/catálogo, o alerta de posible multipack por PVP, para decidir con el usuario.
   - **`new` (nuevos):** artículos de alimentación sin match, proponiendo nombre limpio, marca, `location` (`pantry` o `freezer`) y opción de crear (`CUSTOM-XXXXXXXX`) o ignorar.
   - **`ignored` (ignorados):** bolsas, gastos de envío, artículos de limpieza/higiene por defecto y alias ya marcados como `ignore` (el usuario siempre puede rescatar cualquiera).
   - Además, señala qué productos matcheados están en la **lista de la compra** (`/api/shopping-list`) para proponer quitarlos al aplicar.
3. **Aplicación y aprendizaje (`apply`, solo tras OK explícito):**
   - Crea productos nuevos aprobados (`POST /api/products` con EAN `CUSTOM-[A-Z0-9]{8}`).
   - Actualiza stock (`PATCH /api/inventory/{ean}` con `reason: "purchase"`) o inicia seguimiento (`POST /api/inventory`) enviando siempre `X-HomeStock-Source: ticket`.
   - Elimina de `/api/shopping-list` las líneas que el usuario apruebe quitar.
   - Guarda las decisiones nuevas (`map` con `multiplier` o `ignore`) en `homeStock/data/ticket_aliases.json`.
   - Registra el ticket en `homeStock/data/processed_tickets.json` para evitar importaciones duplicadas.

---

## Arquitectura y ubicación

```text
homeStock/
├── .agents/skills/homestock-ticket/
│   ├── SKILL.md                      # Instrucciones de las 3 fases para el agente
│   └── scripts/
│       ├── ticket_cli.py             # CLI: subcomandos `plan` y `apply` (stdin/archivo JSON → stdout JSON)
│       └── homestock_ticket/
│           ├── __init__.py
│           ├── constants.py          # Constantes, umbrales, palabras clave de no-alimentación/congelado
│           ├── models.py             # Dataclasses de entrada, plan, decisiones y reporte
│           ├── client.py             # HomeStockClient (urllib stdlib, cero deps externas)
│           ├── storage.py            # AliasStore y ProcessedTicketStore (JSON atómico)
│           ├── matcher.py            # Normalización, agregación, heurísticas y ProductMatcher
│           ├── planner.py            # TicketPlanner (orquestación de fase `plan`)
│           └── applier.py            # TicketApplier (orquestación de fase `apply`)
├── data/
│   ├── ticket_aliases.json           # Alias aprendidos (se crea en el primer `apply`)
│   └── processed_tickets.json        # Registro de tickets aplicados (idempotencia)
└── tests/ticket_skill/               # Tests unitarios (>=80% cobertura)

~/.gemini/config/skills.json          # Registra homeStock/.agents/skills globalmente
```

Usar `urllib.request` de la librería estándar en `HomeStockClient` garantiza que la skill funcione desde cualquier entorno/directorio sin depender del `.venv` de `homeStock`.

---

## Clases propuestas, responsabilidades y métodos públicos

### `models.py` (estructuras de datos inmutables)

- `TicketLine`: `raw_name: str`, `quantity: float`, `total_price: float | None`, `weight_kg: float | None`.
- `TicketInput`: `store: str`, `receipt_id: str | None`, `date: str | None`, `total: float | None`, `lines: list[TicketLine]`.
- `AliasRule`: `action: Literal["map", "ignore"]`, `ean: str | None`, `multiplier: float`, `updated_at: str`.
- `PlannedItem`: `raw_name`, `normalized_key`, `status` (`matched` | `ambiguous` | `new` | `ignored`), `ticket_quantity`, `multiplier`, `delta`, `total_price`, `matched_ean`, `matched_name`, `current_stock`, `new_stock`, `location`, `in_shopping_list`, `multipack_hint`, `candidates`, `reason`.
- `TicketPlan`: `fingerprint`, `duplicate_of`, `store`, `items`, `counts`.
- `ApplyDecision`: `raw_name`, `action` (`update` | `create` | `ignore`), `ean`, `name`, `brand`, `quantity`, `multiplier`, `location`, `threshold`, `remove_from_shopping_list`, `save_alias`.
- `ApplyReport`: `fingerprint`, `applied`, `created`, `removed_from_shopping_list`, `aliases_saved`, `errors`.

### `client.py` · `HomeStockClient`

Encapsula toda la comunicación HTTP contra la API de `homeStock` (URL configurable vía `HOMESTOCK_API_URL`, por defecto `http://127.0.0.1:8100`).

| Método público | Entrada | Salida | Errores relevantes |
|---|---|---|---|
| `check_health()` | — | `None` | `HomeStockApiError` (red / status != 200) |
| `list_inventory()` | — | `list[InventoryEntry]` | `HomeStockApiError` |
| `search_products(query)` | `query: str` | `list[CatalogProduct]` | `HomeStockApiError` |
| `list_shopping_list()` | — | `list[ShoppingItem]` | `HomeStockApiError` |
| `create_product(ean, name, brand)` | `str`, `str`, `str \| None` | `CatalogProduct` | `HomeStockApiError` (incl. 409) |
| `resolve_ean(ean)` | `str` | `dict \| None` | `HomeStockApiError` (404 devuelve `None`) |
| `patch_product(ean, fields)` | `str`, `dict` | `dict` | `HomeStockApiError` |
| `lookup_openfoodfacts(ean)` | `str` | `dict \| None` | — (fallback silencioso de red → `None`) |
| `create_inventory(ean, quantity, location, threshold)` | `str`, `float`, `str`, `float` | `dict` | `HomeStockApiError` (404/409/422) |
| `patch_inventory_quantity(ean, new_quantity)` | `str`, `float` | `dict` | `HomeStockApiError` (404/422) |
| `remove_shopping_item(ean)` | `str` | `None` | `HomeStockApiError` (404 ignorado si ya no existe) |

Todas las escrituras de inventario envían `X-HomeStock-Source: ticket`, y `patch_inventory_quantity` envía `reason: "purchase"`.

### `storage.py` · `AliasStore` y `ProcessedTicketStore` (DAOs)

- **`AliasStore`**: gestiona `ticket_aliases.json` con escritura atómica (temporal + `os.replace`).
  - `normalize_key(text: str) -> str`: minúsculas, sin acentos, sin puntuación redundante, espacios colapsados.
  - `find(store: str, raw_name: str) -> AliasRule | None`: busca primero `(store, key)` y si no existe, `("*", key)`.
  - `upsert(store: str, raw_name: str, rule: AliasRule) -> None`
  - `save() -> None` (lanza `StorageError` ante fallo de E/S).
- **`ProcessedTicketStore`**: gestiona `processed_tickets.json`.
  - `build_fingerprint(ticket: TicketInput) -> str`: usa `store + receipt_id` si existe; si no, `store + date + total + hash_lineas`.
  - `find(fingerprint: str) -> dict | None`
  - `record(ticket: TicketInput, fingerprint: str, summary: dict) -> None` (lanza `StorageError`).

### `matcher.py` · `ProductMatcher`

Responsable de la agregación de líneas repetidas, normalización y clasificación determinista.

| Método público | Entrada | Salida | Notas |
|---|---|---|---|
| `aggregate_lines(lines)` | `list[TicketLine]` | `list[TicketLine]` | Agrupa líneas con misma clave normalizada y precio unitario compatible (mantiene separadas líneas con diferencia ≥ 2×, ej. brick suelto vs pack de 6). |
| `is_non_food_default_ignore(raw_name)` | `str` | `bool` | Detecta gastos/bolsas y limpieza/higiene por palabras clave y marcas (`constants.py`). |
| `suggest_location(raw_name)` | `str` | `str` | Devuelve `"freezer"` si contiene términos de congelado/carne fresca habitual de congelador, si no `"pantry"`. |
| `detect_multipack_hint(line)` | `TicketLine` | `str \| None` | Avisa si el PVP o categoría apunta a un pack/docena (leche, refrescos, latas de atún, huevos o palabra "pack"). |
| `detect_brand_conflict(raw_name, candidate_brand)` | `str`, `str \| None` | `str \| None` | Impide match seguro cuando la marca del ticket difiere de la marca del producto candidato en HomeStock. |
| `classify_line(line, store, aliases, inventory, catalog_candidates)` | datos de entrada | `PlannedItem` | Aplica precedencia: 1) alias guardado → 2) no-alimentación por defecto → 3) match exacto/alta similitud → 4) candidatos ambiguos → 5) nuevo. |

### `planner.py` · `TicketPlanner`

Orquesta la fase `plan` (solo lectura).

| Método público | Entrada | Salida | Errores relevantes |
|---|---|---|---|
| `build_plan(ticket)` | `TicketInput` | `TicketPlan` | `HomeStockApiError`, `StorageError` |

### `applier.py` · `TicketApplier`

Orquesta la fase `apply` tras confirmación del usuario.

| Método público | Entrada | Salida | Errores relevantes |
|---|---|---|---|
| `apply(request)` | `ApplyRequest` | `ApplyReport` | `DuplicateTicketError` (si ya procesado y `force=False`), `StorageError` |

Comportamiento ante errores en una línea individual: nunca silencia excepciones; registra el error con contexto en `ApplyReport.errors` y continúa con el resto para devolver un informe completo de qué sí se aplicó y qué falló.

---

## Diagrama de secuencia

```mermaid
sequenceDiagram
    actor U as Usuario
    participant A as Agente (SKILL.md)
    participant P as TicketPlanner
    participant M as ProductMatcher
    participant S as AliasStore / ProcessedStore
    participant C as HomeStockClient
    participant API as homeStock API
    participant AP as TicketApplier

    U->>A: Envía foto / PDF del ticket
    A->>A: Extrae JSON de líneas (descarta PII)
    A->>P: CLI `plan` (TicketInput JSON)
    Note over P: Log `plan_started` (stderr)
    P->>C: check_health(), list_inventory(), list_shopping_list()
    C->>API: GET /api/health, /api/inventory, /api/shopping-list
    API-->>C: 200 OK
    P->>S: find(fingerprint)
    alt Ticket ya procesado
        Note over P: Log `duplicate_ticket_detected`
        P-->>A: TicketPlan (duplicate_of != null)
    end
    loop Por cada línea agregada
        P->>M: classify_line(line, store, aliases, inventory, catalog)
        M->>S: find(store, raw_name)
        M-->>P: PlannedItem (matched | ambiguous | new | ignored)
    end
    Note over P: Log `plan_completed` (contadores)
    P-->>A: TicketPlan JSON (stdout)

    A-->>U: Muestra resumen (Seguros / Dudosos / Nuevos / Ignorados / Lista)
    U->>A: Resuelve dudosos y confirma aplicación

    A->>AP: CLI `apply` (ApplyRequest JSON)
    Note over AP: Log `apply_started`
    AP->>S: find(fingerprint)
    alt Duplicado sin force
        AP-->>A: DuplicateTicketError (exit != 0)
        Note over AP: Log `apply_rejected_duplicate`
    else Válido
        loop Por cada decisión confirmada
            alt action == create
                AP->>C: create_product(CUSTOM-..., name, brand)
                C->>API: POST /api/products
                AP->>C: create_inventory(ean, qty, location, threshold)
                C->>API: POST /api/inventory (X-HomeStock-Source: ticket)
            else action == update
                AP->>C: patch_inventory_quantity(ean, current + delta)
                C->>API: PATCH /api/inventory/{ean} (reason=purchase, source=ticket)
            end
            opt remove_from_shopping_list == true
                AP->>C: remove_shopping_item(ean)
                C->>API: DELETE /api/shopping-list/{ean}
            end
            alt Error HTTP en una línea
                API-->>C: 4xx / 5xx
                C-->>AP: HomeStockApiError
                Note over AP: Log `line_failed` (sin detener el resto)
            else Éxito
                Note over AP: Log `line_applied`
            end
            opt save_alias == true
                AP->>S: upsert(store, raw_name, AliasRule)
            end
        end
        AP->>S: save() aliases + record() ticket
        Note over AP: Log `apply_completed`
        AP-->>A: ApplyReport JSON (stdout)
        A-->>U: Resumen final aplicado (+ errores si los hubo)
    end
```

---

## Observabilidad (ODD)

- **Canal:** logs estructurados en `stderr` (`logger = logging.getLogger("homestock.ticket")`), dejando `stdout` reservado exclusivamente al JSON de salida del CLI.
- **Señales emitidas:**
  - `plan_started` (`store`, `raw_line_count`, `aggregated_line_count`)
  - `duplicate_ticket_detected` (`fingerprint`, `previous_applied_at`)
  - `plan_completed` (`matched`, `ambiguous`, `new`, `ignored`, `shopping_list_hits`, `duration_ms`)
  - `apply_started` (`fingerprint`, `decision_count`, `force`)
  - `line_applied` (`action`, `ean`, `delta`, `removed_from_list`)
  - `line_failed` (`raw_name`, `action`, `error`)
  - `apply_completed` (`applied_count`, `created_count`, `removed_count`, `aliases_saved`, `error_count`)
- **Privacidad:** ninguna señal registra PII del ticket (nombre de cliente, dirección, teléfono, email ni tarjeta) ni credenciales.
- **Verificación en desarrollo:**
  - Tests unitarios comprueban los eventos clave mediante `caplog`.
  - Ejecución real en modo `plan` (solo lectura) contra `http://127.0.0.1:8100` usando las líneas extraídas de `data/tickets/Receipt-30984101.pdf`.

---

## Criterios de aceptación

1. La skill `homestock-ticket` está registrada globalmente en `~/.gemini/config/skills.json` apuntando a `homeStock/.agents/skills`.
2. `plan` es estrictamente de solo lectura: nunca escribe en la API de `homeStock` ni modifica archivos en `data/`.
3. Líneas repetidas del mismo producto en el ticket se agrupan sumando cantidad y precio antes de clasificar.
4. Artículos no alimentarios (limpieza, higiene, bolsas, gastos de envío) se clasifican por defecto como `ignored` (rescatables por el usuario).
5. Alias guardados con `multiplier` (ej. `×6` bricks, `×12` latas) calculan `delta = ticket_quantity * multiplier` automáticamente en compras futuras.
6. Si un producto matcheado está en `/api/shopping-list`, `plan` lo marca (`in_shopping_list: true`) y `apply` lo elimina cuando la decisión lo aprueba.
7. `apply` envía siempre `X-HomeStock-Source: ticket` y `reason: "purchase"`, y genera EANs nuevos con formato `^CUSTOM-[A-Z0-9]{8}$`.
8. Un ticket ya aplicado es detectado por `plan` y rechazado por `apply` salvo `force=True`.
9. Si `apply` falla en una línea (ej. 404/409/500), registra el error sin silenciarlo y devuelve el reporte con las líneas aplicadas y las fallidas.
10. Suite de tests unitarios con cobertura ≥80%, pasando `pytest`, `ruff check` y `ruff format --check`.

---

## Fuera de alcance (para fases posteriores)

- Registrar el `price` del ticket en `stock_movements` (el endpoint actual `PATCH /api/inventory/{ean}` no acepta `price` todavía; se añadirá si se decide explotar histórico de precios).
- Buscar EANs reales en la tabla local de OpenFoodFacts o API externa de Mercadona desde la skill (se puede añadir después si los `CUSTOM-` generan fricción con el escáner del iPad).
- Interfaz web en la PWA para subir tickets (Opción B futura; reutilizará `ticket_aliases.json` como semilla de la futura tabla SQL).

---

## Verificación (2026-12-06)

**Qué se implementó.** Skill global `homestock-ticket` en `.agents/skills/homestock-ticket/` registrada globalmente en `~/.gemini/config/skills.json`, con paquete autocontenido `homestock_ticket` (stdlib puro, sin dependencias externas) y suite de 25 tests en `tests/ticket_skill/`.

**Cómo se comprobó.**

| Comprobación | Resultado |
|---|---|
| `ruff check` y `ruff format --check` sobre skill y tests | Verde (`All checks passed!`) |
| `pytest tests/ticket_skill` con cobertura | `25 passed`, **93 %** de cobertura total |
| Suite completa de `homeStock` (`pytest -q`) | `351 passed` (sin regresiones) |
| Dry-run real (`ticket_cli.py plan`) con `python3` del sistema contra `http://127.0.0.1:8100` usando las 63 líneas de `data/tickets/Receipt-30984101.pdf` (sin PII) | 62 líneas agregadas (agrupó los 2 contramuslos), **22** `matched` (2 marcados `[EN LISTA]`), **21** `ambiguous` (incluyendo los 3 multipacks de leche/Coca-Cola), **11** `new`, **8** `ignored` (limpieza/higiene/envío) en `579 ms`, sin modificar BD ni `data/` |
| Aplicación real del ticket Mercadona `34753253` (202,88 €, 53 líneas) tras resolución uno a uno con fotos de códigos de barras | `applied=32`, `created=1`, `removed=1` (Arándanos de lista), `aliases_saved=41`, `errors=0`; 4 productos enriquecidos con macros/foto; mejoras incorporadas al matcher (`PRICE_SPLIT_RATIO`, conflicto de marca, latas/huevos) y subcomando `resolve-ean` con fallback a OpenFoodFacts online |
