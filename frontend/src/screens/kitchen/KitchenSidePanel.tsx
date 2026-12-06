import { Button } from "@/components";
import type { KitchenHistoryEntry } from "@/hooks";
import type { InventoryWithProductOut, ScanMode } from "@/types";
import { CUSTOM_EAN_PREFIX } from "@/utils/customEan";
import { formatQuantity } from "@/utils/format";
import { describeScan } from "@/utils/scanMessages";

/** Maximum number of quick-tap custom items displayed in the side grid. */
const QUICK_CUSTOM_LIMIT = 12;

/** Props accepted by {@link KitchenSidePanel}. */
interface KitchenSidePanelProps {
  mode: ScanMode;
  inventory: readonly InventoryWithProductOut[];
  history: readonly KitchenHistoryEntry[];
  onQuickScan: (ean: string) => void;
  onUndo: (movementId: number, name: string) => void;
}

/**
 * Selects custom (barcode-less) products relevant for the current kitchen mode.
 *
 * In `consume` mode only items with stock > 0 are offered; in `purchase` mode all custom items
 * appear so the user can restock empty ones too.
 *
 * @param inventory - Full tracked inventory list.
 * @param mode - Active kitchen scan mode.
 * @returns Up to {@link QUICK_CUSTOM_LIMIT} custom items sorted by quantity desc then name.
 */
export function selectQuickCustomItems(
  inventory: readonly InventoryWithProductOut[],
  mode: ScanMode,
): InventoryWithProductOut[] {
  return inventory
    .filter((row) => row.product.ean.startsWith(CUSTOM_EAN_PREFIX))
    .filter((row) => (mode === "consume" ? row.inventory.quantity > 0 : true))
    .sort((a, b) => b.inventory.quantity - a.inventory.quantity || a.product.name.localeCompare(b.product.name, "es"))
    .slice(0, QUICK_CUSTOM_LIMIT);
}

/**
 * Side panel for the iPad kitchen view: quick-tap custom products and recent scan history.
 *
 * @param props - Active mode, inventory list, recent session history and action callbacks.
 * @returns The side panel sections.
 */
export function KitchenSidePanel({ mode, inventory, history, onQuickScan, onUndo }: KitchenSidePanelProps) {
  const customItems = selectQuickCustomItems(inventory, mode);

  return (
    <aside className="flex flex-col gap-6">
      <CustomQuickGrid mode={mode} items={customItems} onQuickScan={onQuickScan} />
      <RecentHistoryList history={history} onUndo={onUndo} />
    </aside>
  );
}

/** Props accepted by {@link CustomQuickGrid}. */
interface CustomQuickGridProps {
  mode: ScanMode;
  items: readonly InventoryWithProductOut[];
  onQuickScan: (ean: string) => void;
}

/**
 * Grid of large touch buttons for barcode-less (`CUSTOM-`) items.
 *
 * @param props - Active mode, filtered items and tap callback.
 * @returns The quick-tap grid card.
 */
function CustomQuickGrid({ mode, items, onQuickScan }: CustomQuickGridProps) {
  const badge = mode === "consume" ? "−1" : "+1";

  return (
    <section className="rounded-xl bg-surface-container p-4">
      <h2 className="mb-3 text-body-lg font-medium text-on-surface">Sin código · toque rápido ({badge})</h2>
      {items.length === 0 ? (
        <p className="text-body-sm text-on-surface-variant">
          {mode === "consume"
            ? "No hay productos sin código con stock ahora mismo."
            : "No tienes productos sin código registrados."}
        </p>
      ) : (
        <div className="grid grid-cols-2 gap-2">
          {items.map((row) => (
            <button
              key={row.product.ean}
              type="button"
              onClick={() => onQuickScan(row.product.ean)}
              className="flex min-h-14 flex-col items-start justify-between rounded-lg bg-surface-container-high p-3 text-left transition active:scale-[0.98]"
            >
              <span className="line-clamp-2 text-body-sm font-medium text-on-surface">{row.product.name}</span>
              <span className="text-caption text-on-surface-variant">
                Stock: {formatQuantity(row.inventory.quantity)}
              </span>
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

/** Props accepted by {@link RecentHistoryList}. */
interface RecentHistoryListProps {
  history: readonly KitchenHistoryEntry[];
  onUndo: (movementId: number, name: string) => void;
}

/**
 * Compact list of the latest kitchen scans with one-tap Undo.
 *
 * @param props - Recent history entries and undo callback.
 * @returns The recent history card.
 */
function RecentHistoryList({ history, onUndo }: RecentHistoryListProps) {
  return (
    <section className="rounded-xl bg-surface-container p-4">
      <h2 className="mb-3 text-body-lg font-medium text-on-surface">Últimas lecturas</h2>
      {history.length === 0 ? (
        <p className="text-body-sm text-on-surface-variant">Aún no has escaneado nada en esta sesión.</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {history.map((entry) => {
            const text = describeScan(entry.result);
            return (
              <li
                key={entry.id}
                className="flex items-center justify-between gap-2 rounded-lg bg-surface-container-high px-3 py-2"
              >
                <div className="min-w-0">
                  <p className={`truncate text-body-sm text-on-surface ${entry.undone ? "line-through opacity-60" : ""}`}>
                    {text.title}
                  </p>
                  <p className="text-caption text-on-surface-variant">
                    {entry.undone ? "Deshecho" : text.detail}
                  </p>
                </div>
                {!entry.undone && entry.result.movement_id != null && (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => onUndo(entry.result.movement_id!, text.title)}
                  >
                    Deshacer
                  </Button>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
