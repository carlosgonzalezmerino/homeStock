import { useEffect, useState } from "react";
import { describeError } from "@/utils/errors";

/** Minimal Screen Wake Lock sentinel shape supported by modern Safari and Chrome. */
interface ScreenWakeLockSentinel {
  released: boolean;
  release: () => Promise<void>;
  addEventListener: (type: "release", listener: () => void) => void;
}

/** Navigator extension exposing the optional Screen Wake Lock API. */
interface WakeLockNavigator {
  wakeLock?: {
    request: (type: "screen") => Promise<ScreenWakeLockSentinel>;
  };
}

/**
 * Requests a Screen Wake Lock while `active` is true so an iPad on the counter stays awake.
 *
 * Browsers without the API (e.g. older iPadOS versions) are handled gracefully: the hook
 * simply reports `false` without throwing.
 *
 * @param active - Whether the screen should be kept awake right now.
 * @returns `true` while a wake lock sentinel is actively held.
 */
export function useWakeLock(active: boolean): boolean {
  const [locked, setLocked] = useState(false);

  useEffect(() => {
    const api = (navigator as unknown as WakeLockNavigator).wakeLock;
    if (!active || !api) {
      setLocked(false);
      return undefined;
    }

    let cancelled = false;
    let sentinel: ScreenWakeLockSentinel | null = null;

    async function acquire(): Promise<void> {
      try {
        const next = await api!.request("screen");
        if (cancelled) {
          void next.release();
          return;
        }
        sentinel = next;
        setLocked(true);
        next.addEventListener("release", () => setLocked(false));
      } catch (error) {
        console.warn(`Screen wake lock unavailable: ${describeError(error)}`);
        setLocked(false);
      }
    }

    void acquire();
    return () => {
      cancelled = true;
      setLocked(false);
      if (sentinel && !sentinel.released) void sentinel.release();
    };
  }, [active]);

  return locked;
}
