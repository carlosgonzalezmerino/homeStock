import type { RefObject } from "react";
import type { CameraFacingMode, ScannerState } from "@/hooks";
import type { ScanMode } from "@/types";

/** Props accepted by {@link KitchenViewfinder}. */
interface KitchenViewfinderProps {
  videoRef: RefObject<HTMLVideoElement>;
  state: ScannerState;
  error: string | null;
  mode: ScanMode;
  facingMode: CameraFacingMode;
  onStart: () => void;
  onStop: () => void;
}

/**
 * Large touch-friendly camera viewfinder tailored for a counter-mounted iPad.
 *
 * When idle or paused, tapping anywhere on the viewfinder unlocks audio/wake lock and
 * restarts scanning in one gesture. Front-camera video is mirrored visually only.
 *
 * @param props - Video ref, scanner lifecycle state, mode, lens and start/stop handlers.
 * @returns The viewfinder frame.
 */
export function KitchenViewfinder({
  videoRef,
  state,
  error,
  mode,
  facingMode,
  onStart,
  onStop,
}: KitchenViewfinderProps) {
  const isScanning = state === "scanning";
  const frameClass = mode === "consume" ? "ring-4 ring-tertiary" : "ring-4 ring-primary";
  const mirrorClass = facingMode === "user" ? "scale-x-[-1]" : "";

  return (
    <div className={`relative aspect-[4/3] w-full overflow-hidden rounded-2xl bg-obsidian-shell ${frameClass}`}>
      <video
        ref={videoRef}
        playsInline
        muted
        aria-label="Visor de cámara de cocina"
        className={`h-full w-full object-cover ${mirrorClass}`}
      />
      {isScanning && (
        <>
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-x-10 top-1/2 h-0.5 -translate-y-1/2 bg-neon-pulse/80"
          />
          <button
            type="button"
            onClick={onStop}
            className="absolute right-3 top-3 inline-flex min-h-11 items-center gap-1 rounded-lg bg-obsidian-shell/80 px-3 text-body-sm text-pure-white"
          >
            <span className="material-symbols-outlined text-lg">pause</span>
            <span>Pausar</span>
          </button>
        </>
      )}
      {state === "starting" && (
        <div className="absolute inset-0 flex items-center justify-center bg-obsidian-shell/75 text-body-lg text-pure-white">
          Activando cámara…
        </div>
      )}
      {(state === "idle" || state === "error") && (
        <button
          type="button"
          onClick={onStart}
          className="absolute inset-0 flex flex-col items-center justify-center gap-3 bg-obsidian-shell/80 p-6 text-center text-pure-white"
        >
          <span className="material-symbols-outlined text-5xl text-neon-pulse">qr_code_scanner</span>
          <span className="text-heading-sm">Toca para activar el escáner</span>
          <span className="text-body-sm text-pure-white/80">
            {error ? `Error de cámara: ${error}` : "Se activarán la cámara y el sonido de confirmación"}
          </span>
        </button>
      )}
    </div>
  );
}
