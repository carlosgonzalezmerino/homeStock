import { useCallback, useEffect, useRef, useState } from "react";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import { postScan, undoMovement } from "@/api/scan";
import { addToShoppingList } from "@/api/shoppingList";
import type { Location, ScanMode, ScanResult } from "@/types";
import { describeError } from "@/utils/errors";
import { playScanFeedback } from "@/utils/scanFeedback";
import { describeScan } from "@/utils/scanMessages";
import { invalidateStockQueries } from "./useMutations";
import { queryKeys } from "./queryKeys";

/** Duration a kitchen scan result banner remains prominent before auto-clearing. */
export const KITCHEN_RESULT_MS = 5000;
/** Idle timeout after which `purchase` mode automatically reverts to `consume`. */
export const KITCHEN_PURCHASE_RESET_MS = 60_000;
/** Number of recent scan entries displayed in the kitchen side panel. */
export const KITCHEN_HISTORY_LIMIT = 5;
/** Error copy displayed when a kitchen scan fails. */
export const KITCHEN_SCAN_ERROR = "No se pudo registrar. Inténtalo de nuevo.";
/** Error copy displayed when undoing a kitchen scan fails. */
export const KITCHEN_UNDO_ERROR = "No se pudo deshacer.";
/** Error copy displayed when adding to the shopping list from kitchen fails. */
export const KITCHEN_LIST_ERROR = "No se pudo añadir a la lista.";

/** One recorded entry in the kitchen session history. */
export interface KitchenHistoryEntry {
  id: number;
  result: ScanResult;
  undone: boolean;
  addedToList: boolean;
}

/** State shown in the prominent kitchen result banner. */
export type KitchenBannerState =
  | { id: number; kind: "result"; result: ScanResult; addedToList: boolean }
  | { id: number; kind: "undone"; name: string }
  | { id: number; kind: "error"; message: string };

/** Public state and actions exposed by {@link useKitchenScan}. */
export interface KitchenScanController {
  mode: ScanMode;
  setMode: (next: ScanMode) => void;
  banner: KitchenBannerState | null;
  history: readonly KitchenHistoryEntry[];
  scan: (ean: string) => Promise<void>;
  undo: (movementId: number, fallbackName?: string) => Promise<void>;
  addResultToList: (ean: string) => Promise<void>;
}

/**
 * Decides whether a scan outcome warrants showing the "+ A la lista" shortcut.
 *
 * @param result - Outcome returned by `POST /api/scan`.
 * @returns `true` when consuming left the product low/empty or it was already empty.
 */
export function shouldOfferShoppingList(result: ScanResult): boolean {
  if (result.mode !== "consume") return false;
  if (result.status === "already_empty") return true;
  return result.status === "applied" && (result.low === true || result.quantity_after === 0);
}

/**
 * Manages the kitchen mode with automatic fallback from `purchase` to `consume` on idle.
 *
 * @returns Current mode, setter and activity touch helper.
 */
function useKitchenMode() {
  const [mode, setModeState] = useState<ScanMode>("consume");
  const [activityTick, setActivityTick] = useState(0);

  const touchActivity = useCallback(() => setActivityTick((n) => n + 1), []);
  const setMode = useCallback((next: ScanMode) => {
    setModeState(next);
    setActivityTick((n) => n + 1);
  }, []);

  useEffect(() => {
    if (mode !== "purchase") return undefined;
    const timer = setTimeout(() => setModeState("consume"), KITCHEN_PURCHASE_RESET_MS);
    return () => clearTimeout(timer);
  }, [mode, activityTick]);

  return { mode, setMode, touchActivity };
}

/**
 * Manages the prominent result banner and its auto-dismiss timer.
 *
 * @returns Current banner state and setter.
 */
function useKitchenBanner() {
  const [banner, setBanner] = useState<KitchenBannerState | null>(null);
  useEffect(() => {
    if (!banner) return undefined;
    const timer = setTimeout(
      () => setBanner((current) => (current?.id === banner.id ? null : current)),
      KITCHEN_RESULT_MS,
    );
    return () => clearTimeout(timer);
  }, [banner]);
  return { banner, setBanner };
}

/**
 * Executes a single kitchen scan (`source="device"`) and updates banner/history.
 *
 * @param mode - Active scan mode.
 * @param location - Location used for newly tracked purchases.
 * @param queryClient - React Query cache to invalidate.
 * @param callbacks - State callbacks for banner, history and id generation.
 * @returns Async function that scans one EAN.
 */
function useKitchenScanAction(
  mode: ScanMode,
  location: Location,
  queryClient: QueryClient,
  callbacks: {
    touchActivity: () => void;
    nextId: () => number;
    setBanner: React.Dispatch<React.SetStateAction<KitchenBannerState | null>>;
    setHistory: React.Dispatch<React.SetStateAction<KitchenHistoryEntry[]>>;
  },
) {
  const { touchActivity, nextId, setBanner, setHistory } = callbacks;
  return useCallback(
    async (ean: string) => {
      touchActivity();
      try {
        const payload = mode === "purchase" ? { ean, mode, location } : { ean, mode };
        const result = await postScan(payload, "device");
        playScanFeedback(describeScan(result).tone);
        const id = nextId();
        setBanner({ id, kind: "result", result, addedToList: false });
        setHistory((prev) => [{ id, result, undone: false, addedToList: false }, ...prev].slice(0, KITCHEN_HISTORY_LIMIT));
        void invalidateStockQueries(queryClient);
      } catch (error) {
        console.warn(`Kitchen scan of ${ean} failed: ${describeError(error)}`);
        playScanFeedback("warning");
        setBanner({ id: nextId(), kind: "error", message: KITCHEN_SCAN_ERROR });
      }
    },
    [mode, location, queryClient, touchActivity, nextId, setBanner, setHistory],
  );
}

/**
 * Orchestrates kitchen kiosk scanning: defaults to `consume`, auto-reverts from `purchase`
 * after inactivity, sends `X-HomeStock-Source: device`, supports undo, shopping-list add,
 * and keeps a short session history.
 *
 * @param location - Active location used when `purchase` starts tracking a new product.
 * @returns Mode state, prominent banner state, recent history and scan/undo/list actions.
 */
export function useKitchenScan(location: Location): KitchenScanController {
  const queryClient = useQueryClient();
  const { mode, setMode, touchActivity } = useKitchenMode();
  const { banner, setBanner } = useKitchenBanner();
  const [history, setHistory] = useState<KitchenHistoryEntry[]>([]);
  const idRef = useRef(0);
  const nextId = useCallback(() => ++idRef.current, []);

  const scan = useKitchenScanAction(mode, location, queryClient, {
    touchActivity,
    nextId,
    setBanner,
    setHistory,
  });

  const undo = useCallback(
    async (movementId: number, fallbackName = "") => {
      try {
        await undoMovement(movementId);
        setHistory((prev) =>
          prev.map((entry) => (entry.result.movement_id === movementId ? { ...entry, undone: true } : entry)),
        );
        setBanner({ id: nextId(), kind: "undone", name: fallbackName || `#${movementId}` });
        void invalidateStockQueries(queryClient);
      } catch (error) {
        console.warn(`Kitchen undo of ${movementId} failed: ${describeError(error)}`);
        setBanner({ id: nextId(), kind: "error", message: KITCHEN_UNDO_ERROR });
      }
    },
    [queryClient, nextId, setBanner],
  );

  const addResultToList = useCallback(
    async (ean: string) => {
      try {
        await addToShoppingList({ ean, quantity: 1 });
        setBanner((prev) => (prev?.kind === "result" && prev.result.ean === ean ? { ...prev, addedToList: true } : prev));
        setHistory((prev) => prev.map((entry) => (entry.result.ean === ean ? { ...entry, addedToList: true } : entry)));
        void queryClient.invalidateQueries({ queryKey: queryKeys.shoppingList() });
      } catch (error) {
        console.warn(`Kitchen shopping list add of ${ean} failed: ${describeError(error)}`);
        setBanner({ id: nextId(), kind: "error", message: KITCHEN_LIST_ERROR });
      }
    },
    [queryClient, nextId, setBanner],
  );

  return { mode, setMode, banner, history, scan, undo, addResultToList };
}
