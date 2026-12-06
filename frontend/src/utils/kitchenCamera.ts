import type { CameraFacingMode } from "@/scanner/BarcodeCameraScanner";

export type { CameraFacingMode } from "@/scanner/BarcodeCameraScanner";

/** localStorage key storing the camera lens preferred for `/cocina`. */
const STORAGE_KEY = "kitchenCamera";
/** Front camera is the default for a counter-mounted iPad facing the user. */
export const DEFAULT_KITCHEN_CAMERA: CameraFacingMode = "user";
const VALID_CAMERAS: readonly CameraFacingMode[] = ["user", "environment"];

/**
 * Reads the preferred camera lens for the kitchen kiosk screen.
 *
 * @returns `"user"` or `"environment"`, defaulting to `"user"` when unset or unavailable.
 */
export function readStoredKitchenCamera(): CameraFacingMode {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    return VALID_CAMERAS.find((value) => value === stored) ?? DEFAULT_KITCHEN_CAMERA;
  } catch (error) {
    console.warn(`Kitchen camera storage unavailable: ${error instanceof Error ? error.message : String(error)}`);
    return DEFAULT_KITCHEN_CAMERA;
  }
}

/**
 * Saves the preferred camera lens for the kitchen kiosk screen.
 *
 * @param facingMode - Lens selected by the user.
 */
export function writeStoredKitchenCamera(facingMode: CameraFacingMode): void {
  if (!VALID_CAMERAS.includes(facingMode)) return;
  try {
    localStorage.setItem(STORAGE_KEY, facingMode);
  } catch (error) {
    console.warn(`Kitchen camera storage unavailable: ${error instanceof Error ? error.message : String(error)}`);
  }
}
