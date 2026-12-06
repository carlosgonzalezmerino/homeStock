import { describe, it, expect, vi, afterEach } from "vitest";
import { renderHook, waitFor } from "@testing-library/react";
import { useWakeLock } from "./useWakeLock";

describe("useWakeLock", () => {
  const originalWakeLock = Object.getOwnPropertyDescriptor(navigator, "wakeLock");

  afterEach(() => {
    if (originalWakeLock) {
      Object.defineProperty(navigator, "wakeLock", originalWakeLock);
    } else {
      Reflect.deleteProperty(navigator, "wakeLock");
    }
    vi.restoreAllMocks();
  });

  it("test_useWakeLock_supportedAndActive_acquiresAndReleasesOnUnmount", async () => {
    const release = vi.fn().mockResolvedValue(undefined);
    const request = vi.fn().mockResolvedValue({
      released: false,
      release,
      addEventListener: vi.fn(),
    });
    Object.defineProperty(navigator, "wakeLock", { value: { request }, configurable: true });

    const { result, unmount } = renderHook(() => useWakeLock(true));

    await waitFor(() => expect(result.current).toBe(true));
    expect(request).toHaveBeenCalledWith("screen");

    unmount();
    expect(release).toHaveBeenCalledTimes(1);
  });

  it("test_useWakeLock_unsupportedBrowser_returnsFalseWithoutError", () => {
    Object.defineProperty(navigator, "wakeLock", { value: undefined, configurable: true });
    const { result } = renderHook(() => useWakeLock(true));
    expect(result.current).toBe(false);
  });

  it("test_useWakeLock_requestFails_warnsAndReturnsFalse", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const request = vi.fn().mockRejectedValue(new Error("battery saver"));
    Object.defineProperty(navigator, "wakeLock", { value: { request }, configurable: true });

    const { result } = renderHook(() => useWakeLock(true));

    await waitFor(() => expect(warn).toHaveBeenCalled());
    expect(result.current).toBe(false);
  });
});
