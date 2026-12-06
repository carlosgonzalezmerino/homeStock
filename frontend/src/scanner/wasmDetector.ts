import {
  BarcodeDetector as WasmBarcodeDetector,
  setZXingModuleOverrides,
  type BarcodeFormat,
} from "barcode-detector/ponyfill";
import zxingWasmUrl from "zxing-wasm/reader/zxing_reader.wasm?url";
import type { DiagnosticLogger } from "./barcodeDetector";

/** Formats enabled in the ZXing-C++ WebAssembly fallback detector. */
export const WASM_FORMATS: readonly BarcodeFormat[] = [
  "ean_13",
  "ean_8",
  "upc_a",
  "upc_e",
  "code_128",
  "qr_code",
];

/** Minimal surface needed by {@link BarcodeCameraScanner} from the WASM detector. */
export interface WasmDetector {
  detect(source: HTMLCanvasElement): Promise<Array<{ rawValue: string }>>;
}

let wasmConfigured = false;

/**
 * Points `zxing-wasm` at the locally bundled `.wasm` asset so the scanner works on a LAN
 * without reaching an external CDN.
 */
function configureLocalWasm(): void {
  if (wasmConfigured) return;
  setZXingModuleOverrides({
    locateFile: (path: string, prefix: string) => (path.endsWith(".wasm") ? zxingWasmUrl : `${prefix}${path}`),
  });
  wasmConfigured = true;
}

/**
 * Creates a ZXing-C++ WebAssembly barcode detector for browsers without native `BarcodeDetector`
 * (notably Safari on iOS and iPadOS).
 *
 * @param log - Diagnostic logger for the scanner debug panel.
 * @returns A detector whose `detect(canvas)` API matches the native BarcodeDetector.
 */
export function createWasmBarcodeDetector(log: DiagnosticLogger): WasmDetector {
  configureLocalWasm();
  log("ZXing-WASM fallback: local wasm configured");
  return new WasmBarcodeDetector({ formats: [...WASM_FORMATS] });
}
