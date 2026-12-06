import type { ScanMode } from "@/types";

/** Props accepted by {@link KitchenModeBar}. */
interface KitchenModeBarProps {
  mode: ScanMode;
  onChange: (next: ScanMode) => void;
}

const CONSUME_ACTIVE = "bg-tertiary text-on-primary shadow-sm";
const PURCHASE_ACTIVE = "bg-primary text-on-primary shadow-sm";
const INACTIVE = "bg-surface-container text-on-surface-variant";

/**
 * Large two-button mode switch for the kitchen kiosk.
 *
 * Consume uses the warning accent (`tertiary`), never the action green. Purchase uses `primary`
 * and reminds the user that it auto-reverts to consume after idle.
 *
 * @param props - Active scan mode and change handler.
 * @returns The mode toggle bar and explanatory subtitle.
 */
export function KitchenModeBar({ mode, onChange }: KitchenModeBarProps) {
  const isConsume = mode === "consume";

  return (
    <div className="flex flex-col gap-2">
      <div role="radiogroup" aria-label="Modo de escaneo en cocina" className="grid grid-cols-2 gap-3">
        <button
          type="button"
          role="radio"
          aria-checked={isConsume}
          onClick={() => onChange("consume")}
          className={`flex min-h-16 items-center justify-center gap-2 rounded-xl px-4 text-heading-sm font-semibold transition ${
            isConsume ? CONSUME_ACTIVE : INACTIVE
          }`}
        >
          <span className="material-symbols-outlined text-2xl">remove_circle</span>
          <span>Gastar (−1)</span>
        </button>
        <button
          type="button"
          role="radio"
          aria-checked={!isConsume}
          onClick={() => onChange("purchase")}
          className={`flex min-h-16 items-center justify-center gap-2 rounded-xl px-4 text-heading-sm font-semibold transition ${
            !isConsume ? PURCHASE_ACTIVE : INACTIVE
          }`}
        >
          <span className="material-symbols-outlined text-2xl">add_circle</span>
          <span>Añadir (+1)</span>
        </button>
      </div>
      <p
        role="status"
        className={`rounded-lg px-4 py-2 text-center text-body-sm ${
          isConsume ? "bg-tertiary-container text-on-tertiary-container" : "bg-surface-container text-on-surface-variant"
        }`}
      >
        {isConsume
          ? "Modo gastar · cada lectura resta 1 unidad"
          : "Modo añadir · cada lectura suma 1 unidad (vuelve a Gastar tras 1 min sin uso)"}
      </p>
    </div>
  );
}
