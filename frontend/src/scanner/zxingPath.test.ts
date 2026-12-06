import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { BarcodeCameraScanner, ZXING_DECODE_INTERVAL_MS } from "./BarcodeCameraScanner";
import { createCallbacks, fakeStream, fakeTrack, makeVideo } from "./testDoubles";

/** The WASM detector's detect call, which each test programs. */
const detectWasm = vi.hoisted(() => vi.fn());

vi.mock("./wasmDetector", () => ({
  createWasmBarcodeDetector: () => ({
    detect: detectWasm,
  }),
}));

/** Queue of animation-frame callbacks that the test runs by hand. */
let frameQueue: Array<() => unknown> = [];
let clock = 0;

/**
 * Runs the next queued animation frame at the given time.
 *
 * @param at - What `performance.now()` returns during the frame, in milliseconds.
 */
async function runFrameAt(at: number): Promise<void> {
  clock = at;
  const next = frameQueue.shift();
  if (next) await next();
  await Promise.resolve();
}

/**
 * Creates a fake `<video>` element reporting HD dimensions as a playing camera stream does.
 *
 * @returns Video element with `videoWidth = 1280` and `videoHeight = 720`.
 */
function makeReadyVideo(): HTMLVideoElement {
  const video = makeVideo();
  Object.defineProperty(video, "videoWidth", { value: 1280, configurable: true });
  Object.defineProperty(video, "videoHeight", { value: 720, configurable: true });
  return video;
}

/**
 * Starts a scanner on the WASM fallback path, used when the browser has no `BarcodeDetector`.
 *
 * @param track - The camera track to observe.
 * @param video - Optional video element override.
 * @returns The scanner and the recorded callbacks.
 */
async function startWasmScanner(track = fakeTrack(), video = makeReadyVideo()) {
  vi.stubGlobal("navigator", { mediaDevices: { getUserMedia: vi.fn().mockResolvedValue(fakeStream(track)) } });
  const callbacks = createCallbacks();
  const scanner = new BarcodeCameraScanner(callbacks.options);
  await scanner.start(video);
  return { scanner, callbacks, track };
}

beforeEach(() => {
  frameQueue = [];
  clock = 0;
  detectWasm.mockReset();
  vi.stubGlobal("requestAnimationFrame", (callback: () => unknown) => {
    frameQueue.push(callback);
    return frameQueue.length;
  });
  vi.stubGlobal("cancelAnimationFrame", vi.fn());
  vi.spyOn(performance, "now").mockImplementation(() => clock);
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({ drawImage: vi.fn() } as never);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("ZXing-WASM frame loop (browsers without BarcodeDetector)", () => {
  it("test_wasmLoop_browserWithoutNativeDetector_usesTheWasmPath", async () => {
    const { callbacks } = await startWasmScanner();
    expect(callbacks.logs).toContain("ZXing-WASM fallback: starting frame loop");
  });

  it("test_wasmLoop_codeFound_reportsItAndReleasesTheCamera", async () => {
    detectWasm.mockResolvedValue([{ rawValue: "8410376003139" }]);
    const { callbacks, track } = await startWasmScanner();
    await runFrameAt(1000);
    expect(callbacks.detected).toEqual(["8410376003139"]);
    expect(track.stop).toHaveBeenCalledOnce();
  });

  it("test_wasmLoop_nothingInFrame_keepsScanningWithoutLoggingAnError", async () => {
    detectWasm.mockResolvedValue([]);
    const { callbacks } = await startWasmScanner();
    await runFrameAt(1000);
    expect(frameQueue).toHaveLength(1);
    expect(callbacks.logs.some((line) => line.startsWith("decode ERR"))).toBe(false);
  });

  it("test_wasmLoop_zeroSizeVideoFrame_skipsDecodeSafely", async () => {
    const emptyVideo = { ...makeVideo(), videoWidth: 0, videoHeight: 0 } as unknown as HTMLVideoElement;
    await startWasmScanner(fakeTrack(), emptyVideo);
    await runFrameAt(1000);
    expect(detectWasm).not.toHaveBeenCalled();
  });

  it("test_wasmLoop_framesCloserThanTheInterval_decodeOnlyOnce", async () => {
    detectWasm.mockResolvedValue([]);
    await startWasmScanner();
    await runFrameAt(1000);
    await runFrameAt(1000 + ZXING_DECODE_INTERVAL_MS - 1);
    expect(detectWasm).toHaveBeenCalledTimes(1);
  });

  it("test_wasmLoop_frameAfterTheInterval_decodesAgain", async () => {
    detectWasm.mockResolvedValue([]);
    await startWasmScanner();
    await runFrameAt(1000);
    await runFrameAt(1000 + ZXING_DECODE_INTERVAL_MS);
    expect(detectWasm).toHaveBeenCalledTimes(2);
  });

  it("test_wasmLoop_stoppedBeforeTheNextFrame_doesNotDecodeAgain", async () => {
    detectWasm.mockResolvedValue([]);
    const { scanner } = await startWasmScanner();
    await runFrameAt(1000);
    scanner.stop();
    await runFrameAt(2000);
    expect(detectWasm).toHaveBeenCalledTimes(1);
  });

  it("test_wasmLoop_unexpectedDecoderError_isLoggedAndScanningContinues", async () => {
    detectWasm.mockRejectedValue(new Error("decoder crashed"));
    const { callbacks } = await startWasmScanner();
    await runFrameAt(1000);
    expect(callbacks.logs).toContain("decode ERR: decoder crashed");
    expect(frameQueue).toHaveLength(1);
  });

  it("test_wasmLoop_noCanvasContext_isLoggedInsteadOfCrashing", async () => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
    const { callbacks } = await startWasmScanner();
    await runFrameAt(1000);
    expect(callbacks.logs).toContain("decode ERR: Canvas 2D context unavailable");
  });
});
