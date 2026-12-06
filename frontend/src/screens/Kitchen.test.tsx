import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { http, HttpResponse } from "msw";
import { server } from "@/test/server";
import { trackedFixture } from "@/test/fixtures";
import { ActiveLocationProvider } from "@/location";
import { ThemeProvider } from "@/theme";
import { AppRoutes } from "@/AppRoutes";
import { KITCHEN_PURCHASE_RESET_MS } from "@/hooks/useKitchenScan";
import type { ScanResult } from "@/types";
import { Kitchen } from "./Kitchen";

const scannerDouble = vi.hoisted(() => ({
  start: vi.fn(),
  stop: vi.fn(),
  state: "scanning" as "idle" | "starting" | "scanning" | "error",
  onDetect: undefined as ((code: string) => void) | undefined,
  options: undefined as { continuous?: boolean; facingMode?: string } | undefined,
}));

vi.mock("@/hooks/useScanner", () => ({
  useScanner: (
    onDetect: (code: string) => void,
    options?: { continuous?: boolean; facingMode?: string },
  ) => {
    scannerDouble.onDetect = onDetect;
    scannerDouble.options = options;
    return {
      ref: { current: null },
      state: scannerDouble.state,
      error: null,
      debugInfo: [],
      start: scannerDouble.start,
      stop: scannerDouble.stop,
    };
  },
}));

const VALID_EAN = "8410376003139";
const CUSTOM_EAN = "CUSTOM-6X0CUKDG";

function renderKitchen() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ActiveLocationProvider>
        <MemoryRouter initialEntries={["/cocina"]}>
          <Kitchen />
        </MemoryRouter>
      </ActiveLocationProvider>
    </QueryClientProvider>,
  );
}

function makeConsumeResult(overrides: Partial<ScanResult> = {}): ScanResult {
  return {
    status: "applied",
    mode: "consume",
    ean: VALID_EAN,
    name: "Leche Entera",
    unit: "units",
    quantity_before: 1,
    quantity_after: 0,
    movement_id: 91,
    low: true,
    ...overrides,
  };
}

describe("Kitchen screen (/cocina)", () => {
  beforeEach(() => {
    localStorage.clear();
    scannerDouble.state = "scanning";
    scannerDouble.start.mockReset();
    scannerDouble.stop.mockReset();
    server.use(
      http.get("/api/inventory", () =>
        HttpResponse.json([
          trackedFixture(
            { ean: CUSTOM_EAN, quantity: 3, threshold: 1, location: "freezer" },
            { ean: CUSTOM_EAN, name: "Contramuslos" },
          ),
        ]),
      ),
    );
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("test_kitchen_initialRender_startsInConsumeWithFrontCameraWithoutTouchingScanMode", () => {
    renderKitchen();

    expect(screen.getByRole("radio", { name: /Gastar/i })).toHaveAttribute("aria-checked", "true");
    expect(scannerDouble.options).toEqual({ continuous: true, facingMode: "user" });
    expect(localStorage.getItem("scanMode")).toBeNull();
  });

  it("test_kitchen_scanConsumeToZero_sendsDeviceHeaderOffersListAndUndo", async () => {
    let sentSource: string | null = null;
    let addedBody: Record<string, unknown> | null = null;
    let undoneId: string | null = null;

    server.use(
      http.post("/api/scan", async ({ request }) => {
        sentSource = request.headers.get("X-HomeStock-Source");
        return HttpResponse.json(makeConsumeResult());
      }),
      http.post("/api/shopping-list", async ({ request }) => {
        addedBody = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json({ ean: VALID_EAN, name: "Leche Entera", quantity: 1, checked: false, in_stock: 0, unit: "units" }, { status: 201 });
      }),
      http.post("/api/movements/:id/undo", ({ params }) => {
        undoneId = String(params.id);
        return HttpResponse.json({ id: 92, ean: VALID_EAN, delta: 1, quantity_after: 1, reason: "adjust", source: "undo", undone: false, created_at: "2026-12-06T11:00:00" });
      }),
    );

    renderKitchen();
    await act(async () => {
      scannerDouble.onDetect?.(VALID_EAN);
    });

    await waitFor(() => expect(screen.getAllByText("Leche Entera").length).toBeGreaterThan(0));
    expect(sentSource).toBe("device");

    fireEvent.click(screen.getByRole("button", { name: "+ A la lista" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "✓ En la lista" })).toBeDisabled());
    expect(addedBody).toEqual({ ean: VALID_EAN, quantity: 1 });

    fireEvent.click(screen.getAllByRole("button", { name: "Deshacer" })[0]);
    await waitFor(() => expect(screen.getByText(/✓ Deshecho · Leche Entera/)).toBeInTheDocument());
    expect(undoneId).toBe("91");
  });

  it("test_kitchen_purchaseMode_autoResetsToConsumeAfterIdle", () => {
    vi.useFakeTimers();
    renderKitchen();

    fireEvent.click(screen.getByRole("radio", { name: /Añadir/i }));
    expect(screen.getByRole("radio", { name: /Añadir/i })).toHaveAttribute("aria-checked", "true");

    act(() => {
      vi.advanceTimersByTime(KITCHEN_PURCHASE_RESET_MS);
    });

    expect(screen.getByRole("radio", { name: /Gastar/i })).toHaveAttribute("aria-checked", "true");
  });

  it("test_kitchen_toggleCamera_persistsPreferenceAndStopsActiveScanner", () => {
    renderKitchen();

    fireEvent.click(screen.getByRole("button", { name: /Cámara frontal/i }));

    expect(localStorage.getItem("kitchenCamera")).toBe("environment");
    expect(scannerDouble.stop).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: /Cámara trasera/i })).toBeInTheDocument();
  });

  it("test_kitchen_customQuickButton_scansCustomProductAsDevice", async () => {
    let sentBody: Record<string, unknown> | null = null;
    server.use(
      http.post("/api/scan", async ({ request }) => {
        sentBody = (await request.json()) as Record<string, unknown>;
        return HttpResponse.json(
          makeConsumeResult({ ean: CUSTOM_EAN, name: "Contramuslos", quantity_before: 3, quantity_after: 2, low: false }),
        );
      }),
    );

    renderKitchen();
    const quickButton = await screen.findByRole("button", { name: /Contramuslos/i });
    fireEvent.click(quickButton);

    await waitFor(() => expect(sentBody).toEqual({ ean: CUSTOM_EAN, mode: "consume" }));
  });

  it("test_kitchen_scanFailure_showsWarningBannerAndLogs", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    server.use(http.post("/api/scan", () => HttpResponse.json({ detail: "fail" }, { status: 500 })));

    renderKitchen();
    await act(async () => {
      scannerDouble.onDetect?.(VALID_EAN);
    });

    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("No se pudo registrar"));
    expect(warn).toHaveBeenCalled();
  });

  it("test_appRoutes_settingsLinkOpensFullScreenKitchenWithoutBottomNav", () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <ThemeProvider>
        <QueryClientProvider client={client}>
          <ActiveLocationProvider>
            <MemoryRouter initialEntries={["/settings"]}>
              <AppRoutes />
            </MemoryRouter>
          </ActiveLocationProvider>
        </QueryClientProvider>
      </ThemeProvider>,
    );

    fireEvent.click(screen.getByRole("link", { name: /Modo cocina \(iPad\)/i }));

    expect(screen.getByRole("radio", { name: /Gastar/i })).toBeInTheDocument();
    expect(screen.queryByRole("navigation")).not.toBeInTheDocument();
  });
});
