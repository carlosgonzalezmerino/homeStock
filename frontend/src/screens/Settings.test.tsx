import { describe, it, expect } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { ThemeProvider } from "@/theme";
import { Settings } from "./Settings";

function renderSettings() {
  return render(
    <MemoryRouter>
      <ThemeProvider>
        <Settings />
      </ThemeProvider>
    </MemoryRouter>,
  );
}

describe("Settings — scanner diagnostics", () => {
  it("test_diagnosticsSwitch_startsOff", () => {
    renderSettings();
    expect(screen.getByRole("checkbox", { name: "Diagnóstico del escáner" })).not.toBeChecked();
  });

  it("test_diagnosticsSwitch_turnedOn_isStored", () => {
    renderSettings();
    fireEvent.click(screen.getByRole("checkbox", { name: "Diagnóstico del escáner" }));
    expect(screen.getByRole("checkbox", { name: "Diagnóstico del escáner" })).toBeChecked();
    expect(localStorage.getItem("scannerDiagnostics")).toBe("on");
  });

  it("test_diagnosticsSwitch_storedOn_isShownChecked", () => {
    localStorage.setItem("scannerDiagnostics", "on");
    renderSettings();
    expect(screen.getByRole("checkbox", { name: "Diagnóstico del escáner" })).toBeChecked();
  });

  it("test_settings_kitchenModeLink_pointsToCocina", () => {
    renderSettings();
    expect(screen.getByRole("link", { name: /Modo cocina \(iPad\)/i })).toHaveAttribute("href", "/cocina");
  });
});
