import { useCallback, useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { postScan, undoMovement } from "@/api/scan";
import type { Location, ScanMode } from "@/types";
import type { SheetState } from "@/utils/scanSheet";
import { describeScan } from "@/utils/scanMessages";
import { playScanFeedback } from "@/utils/scanFeedback";
import { describeError } from "@/utils/errors";
import { invalidateStockQueries } from "./useMutations";
import type { PurchaseSession } from "./usePurchaseSession";

/** How long the result sheet stays on screen before it closes itself. */
export const RESULT_SHEET_MS = 2500;
/** Shown when a scan could not be registered. */
export const SCAN_ERROR_MESSAGE = "No se pudo registrar. Inténtalo de nuevo.";
/** Shown when an undo could not be done. */
export const UNDO_ERROR_MESSAGE = "No se pudo deshacer.";

export type { SheetState } from "@/utils/scanSheet";

/** What {@link useBurstScan} needs to know about the screen. */
interface BurstOptions {
  /** `purchase` adds a unit, `consume` takes one out. */
  mode: ScanMode;
  /** Where a product that was not tracked goes. */
  location: Location;
  session: PurchaseSession;
}

/**
 * The sheet that answers a scan: what it shows, and when it closes by itself.
 *
 * @returns The sheet to show, a function that shows a new one, and one that closes it.
 */
function useResultSheet() {
  const [sheet, setSheet] = useState<SheetState | null>(null);
  const nextId = useRef(0);

  const show = useCallback((state: DistributiveOmit<SheetState, "id">) => {
    setSheet({ ...state, id: ++nextId.current } as SheetState);
  }, []);

  useEffect(() => {
    if (!sheet) return undefined;
    const timer = setTimeout(() => setSheet((current) => (current?.id === sheet.id ? null : current)), RESULT_SHEET_MS);
    return () => clearTimeout(timer);
  }, [sheet]);

  const dismiss = useCallback(() => setSheet(null), []);
  return { sheet, show, dismiss };
}

/** Function that puts a new state on the result sheet. */
type ShowSheet = ReturnType<typeof useResultSheet>["show"];

/**
 * The action that sends one code to the backend and answers with a beep, a vibration and a sheet.
 *
 * @param options - The mode, where new products go, and the session that records purchases.
 * @param show - Puts a state on the result sheet.
 * @returns A function that scans one EAN.
 */
function useScanAction({ mode, location, session }: BurstOptions, show: ShowSheet) {
  const queryClient = useQueryClient();
  return useCallback(
    async (ean: string) => {
      try {
        const result = await postScan(mode === "purchase" ? { ean, mode, location } : { ean, mode });
        playScanFeedback(describeScan(result).tone);
        if (mode === "purchase") session.recordScan(result);
        show({ kind: "result", result });
        void invalidateStockQueries(queryClient);
      } catch (error) {
        console.warn(`Scan of ${ean} failed: ${describeError(error)}`);
        playScanFeedback("warning");
        show({ kind: "error", message: SCAN_ERROR_MESSAGE });
      }
    },
    [mode, location, session, queryClient, show],
  );
}

/**
 * The action that takes back the change the open sheet is showing.
 *
 * @param sheet - The sheet that is on screen, if any.
 * @param session - The shopping session, which loses the unit.
 * @param show - Puts a state on the result sheet.
 * @returns A function that undoes the last scan. It does nothing without an undoable sheet.
 */
function useUndoAction(sheet: SheetState | null, session: PurchaseSession, show: ShowSheet) {
  const queryClient = useQueryClient();
  return useCallback(async () => {
    if (sheet?.kind !== "result" || sheet.result.movement_id == null) return;
    const { result } = sheet;
    const movementId = result.movement_id as number;
    try {
      await undoMovement(movementId);
      if (result.mode === "purchase") session.recordUndo(result.ean, movementId);
      show({ kind: "undone", name: result.name ?? result.ean });
      void invalidateStockQueries(queryClient);
    } catch (error) {
      console.warn(`Undo of ${movementId} failed: ${describeError(error)}`);
      show({ kind: "error", message: UNDO_ERROR_MESSAGE });
    }
  }, [sheet, session, queryClient, show]);
}

/**
 * Scans codes one after another without leaving the screen: each one is sent to the backend,
 * answered with a beep, a vibration and a sheet, and can be undone while the sheet is open.
 *
 * @param options - The mode, where new products go, and the session that records purchases.
 * @returns The sheet to show, and the actions to scan a code, undo the last scan and close the sheet.
 */
export function useBurstScan(options: BurstOptions) {
  const { sheet, show, dismiss } = useResultSheet();
  const scan = useScanAction(options, show);
  const undo = useUndoAction(sheet, options.session, show);
  return { sheet, scan, undo, dismiss };
}

/** `Omit` that works on each member of a union instead of on the union as a whole. */
type DistributiveOmit<T, K extends keyof never> = T extends unknown ? Omit<T, K> : never;
