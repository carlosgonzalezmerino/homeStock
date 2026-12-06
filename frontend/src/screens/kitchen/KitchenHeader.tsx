import { Link } from "react-router-dom";
import type { CameraFacingMode } from "@/hooks";

/** Props accepted by {@link KitchenHeader}. */
interface KitchenHeaderProps {
  facingMode: CameraFacingMode;
  wakeLocked: boolean;
  onToggleCamera: () => void;
}

/**
 * Compact full-width top bar for the `/cocina` kiosk view.
 *
 * @param props - Active camera lens, wake lock status and camera switch handler.
 * @returns The kiosk header with camera toggle and exit link.
 */
export function KitchenHeader({ facingMode, wakeLocked, onToggleCamera }: KitchenHeaderProps) {
  const cameraLabel = facingMode === "user" ? "Cámara frontal" : "Cámara trasera";

  return (
    <header className="flex h-16 items-center justify-between bg-obsidian-shell px-4 sm:px-6">
      <div className="flex items-center gap-3">
        <span className="text-body-lg text-pure-white">
          home<span className="text-neon-pulse">Stock</span>
        </span>
        <span className="rounded-full bg-surface-container-high px-3 py-0.5 text-caption text-on-surface-variant">
          Cocina
        </span>
        {wakeLocked && (
          <span className="hidden items-center gap-1 text-caption text-on-surface-variant sm:inline-flex">
            <span className="material-symbols-outlined text-base">wb_sunny</span>
            Pantalla activa
          </span>
        )}
      </div>
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={onToggleCamera}
          className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-surface-container-high px-3 text-body-sm text-on-surface"
        >
          <span className="material-symbols-outlined text-lg">cameraswitch</span>
          <span>{cameraLabel}</span>
        </button>
        <Link
          to="/"
          className="inline-flex min-h-11 items-center gap-1 rounded-lg border border-outline-variant px-3 text-body-sm text-pure-white"
        >
          <span className="material-symbols-outlined text-lg">close</span>
          <span>Salir</span>
        </Link>
      </div>
    </header>
  );
}
