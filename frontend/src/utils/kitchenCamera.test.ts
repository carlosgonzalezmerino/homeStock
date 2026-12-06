import { describe, it, expect, beforeEach, vi } from "vitest";
import {
  DEFAULT_KITCHEN_CAMERA,
  readStoredKitchenCamera,
  writeStoredKitchenCamera,
} from "./kitchenCamera";

describe("kitchenCamera storage", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it("test_readStoredKitchenCamera_emptyStorage_returnsFrontCamera", () => {
    expect(readStoredKitchenCamera()).toBe(DEFAULT_KITCHEN_CAMERA);
    expect(DEFAULT_KITCHEN_CAMERA).toBe("user");
  });

  it("test_writeStoredKitchenCamera_validValue_persistsAndReadsBack", () => {
    writeStoredKitchenCamera("environment");
    expect(readStoredKitchenCamera()).toBe("environment");
    writeStoredKitchenCamera("user");
    expect(readStoredKitchenCamera()).toBe("user");
  });

  it("test_readStoredKitchenCamera_invalidStoredValue_fallsBackToDefault", () => {
    localStorage.setItem("kitchenCamera", "sideways");
    expect(readStoredKitchenCamera()).toBe(DEFAULT_KITCHEN_CAMERA);
  });

  it("test_readStoredKitchenCamera_storageThrows_warnsAndReturnsDefault", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("denied");
    });

    expect(readStoredKitchenCamera()).toBe(DEFAULT_KITCHEN_CAMERA);
    expect(warn).toHaveBeenCalled();
  });
});
