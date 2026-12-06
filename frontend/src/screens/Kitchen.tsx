import { useState } from "react";
import { useInventory, useKitchenScan, useScanner, useWakeLock, type CameraFacingMode } from "@/hooks";
import { useActiveLocation } from "@/location";
import { isDiagnosticsEnabled } from "@/utils/diagnostics";
import { readStoredKitchenCamera, writeStoredKitchenCamera } from "@/utils/kitchenCamera";
import { prepareScanFeedback } from "@/utils/scanFeedback";
import { normalizeTypedEan } from "./Scan";
import { KitchenHeader } from "./kitchen/KitchenHeader";
import { KitchenModeBar } from "./kitchen/KitchenModeBar";
import { KitchenResultBanner } from "./kitchen/KitchenResultBanner";
import { KitchenSidePanel } from "./kitchen/KitchenSidePanel";
import { KitchenViewfinder } from "./kitchen/KitchenViewfinder";

/**
 * Full-screen kitchen kiosk page (`/cocina`) built for a fixed iPad on the counter.
 *
 * Defaults to `consume` (−1) with front camera, auto-reverts from `purchase` after idle,
 * tags every scan as `X-HomeStock-Source: device`, keeps the screen awake when supported,
 * and offers quick-tap access to barcode-less (`CUSTOM-`) items.
 *
 * @returns The kitchen kiosk screen.
 */
export function Kitchen() {
  const { location } = useActiveLocation();
  const [facingMode, setFacingMode] = useState<CameraFacingMode>(readStoredKitchenCamera);
  const [unrecognizedCode, setUnrecognizedCode] = useState<string | null>(null);
  const kitchen = useKitchenScan(location);
  const { data: inventory = [] } = useInventory();
  const showDiagnostics = import.meta.env.DEV || isDiagnosticsEnabled();

  const scanner = useScanner(
    (rawValue) => {
      const ean = normalizeTypedEan(rawValue);
      setUnrecognizedCode(ean === null ? rawValue : null);
      if (ean !== null) void kitchen.scan(ean);
    },
    { continuous: true, facingMode },
  );

  const wakeLocked = useWakeLock(scanner.state === "scanning");

  function handleStart(): void {
    prepareScanFeedback();
    void scanner.start();
  }

  function handleToggleCamera(): void {
    const next: CameraFacingMode = facingMode === "user" ? "environment" : "user";
    const wasActive = scanner.state === "scanning" || scanner.state === "starting";
    setFacingMode(next);
    writeStoredKitchenCamera(next);
    if (wasActive) scanner.stop();
  }

  return (
    <div className="min-h-screen bg-background text-on-background">
      <KitchenHeader facingMode={facingMode} wakeLocked={wakeLocked} onToggleCamera={handleToggleCamera} />
      <main className="mx-auto grid max-w-6xl gap-6 p-4 sm:p-6 lg:grid-cols-[1.2fr_1fr]">
        <section className="flex flex-col gap-4">
          <KitchenModeBar mode={kitchen.mode} onChange={kitchen.setMode} />
          <KitchenViewfinder
            videoRef={scanner.ref}
            state={scanner.state}
            error={scanner.error}
            mode={kitchen.mode}
            facingMode={facingMode}
            onStart={handleStart}
            onStop={scanner.stop}
          />
          {unrecognizedCode && (
            <p role="status" className="rounded-lg bg-surface-container-high px-4 py-2 text-body-sm text-on-surface">
              Código no reconocido: <span className="font-mono">{unrecognizedCode}</span>
            </p>
          )}
          {kitchen.banner && (
            <KitchenResultBanner
              banner={kitchen.banner}
              onUndo={(id, name) => void kitchen.undo(id, name)}
              onAddToList={(ean) => void kitchen.addResultToList(ean)}
            />
          )}
          {showDiagnostics && scanner.debugInfo.length > 0 && (
            <pre className="overflow-x-auto rounded-lg bg-surface-container p-3 font-mono text-caption text-on-surface-variant">
              {scanner.debugInfo.join("\n")}
            </pre>
          )}
        </section>
        <KitchenSidePanel
          mode={kitchen.mode}
          inventory={inventory}
          history={kitchen.history}
          onQuickScan={(ean) => {
            prepareScanFeedback();
            void kitchen.scan(ean);
          }}
          onUndo={(id, name) => void kitchen.undo(id, name)}
        />
      </main>
    </div>
  );
}
