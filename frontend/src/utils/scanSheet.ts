import type { ScanResult } from "@/types";

/**
 * What the result sheet of the scan screen is showing. Every state has an id, so a newer one
 * replaces an older one and the older one's timer cannot close the newer sheet.
 */
export type SheetState =
  | { kind: "result"; id: number; result: ScanResult }
  | { kind: "undone"; id: number; name: string }
  | { kind: "error"; id: number; message: string };
