# Spec 02 · Modo cocina (`/cocina`) para iPad fijo

**Cubre:** H-02 adaptado a escaneo continuo en encimera (iPad Pro antiguo, solo cámara)
**Estado:** implementada y verificada (2026-12-06). Ver [Verificación](#verificación-2026-12-06). Pendiente de comprobación física en el iPad Pro 2015 sobre HTTPS.
**Toca la BD / API:** no (reutiliza `POST /api/scan` con `X-HomeStock-Source: device`, `POST /api/movements/{id}/undo`, `POST /api/shopping-list` y `GET /api/inventory`).
**Depende de:** v0.3 Specs 01, 02 y 03 (`POST /api/scan`, movimientos con `undo`, `BarcodeCameraScanner` continuo).

---

## El problema

La pantalla móvil `/scan` está diseñada para uso puntual desde el teléfono: arranca siempre en modo `Detalle` (nunca en `Gastar`), usa la cámara trasera, requiere pulsar «Activar cámara» en cada visita y muestra una hoja pequeña pensada para un móvil en la mano.

En un iPad fijo en la cocina junto a la basura o la encimera, el gesto que queremos habilitar es **envase vacío → enseñar a la cámara → pita → a la basura**, con la mínima fricción posible y la opción rápida de cambiar temporalmente a **Añadir (`+1`)** o retirar productos sin código de barras (`CUSTOM-XXXXXXXX`).

---

## Decisiones de diseño

1. **Ruta dedicada `/cocina` fuera de `AppShell`:**
   - Ocupa la pantalla completa del iPad (sin cabecera móvil ni `BottomNav`), en diseño de 2 columnas en apaisado (`lg:grid-cols-[1.2fr_1fr]`) y 1 columna en vertical.
   - Incluye botón discreto «Salir» hacia `/` y entrada directa desde `Ajustes` (`/settings`) para abrirlo sin escribir la URL.
   - **No altera ninguna regla de `/scan` móvil:** `scanMode.ts` sigue sin guardar ni restaurar `consume`.
2. **Arranca siempre en `Gastar (−1)` con auto-vuelta:**
   - En `/cocina` el modo inicial es `consume` (estilado en tono `tertiary` de aviso, nunca en verde, respetando la regla S-04).
   - Conmutar a `Añadir (+1)` (en verde `primary`) inicia un temporizador de inactividad (`KITCHEN_PURCHASE_RESET_MS = 60_000` ms). Cada escaneo en `Añadir` reinicia el reloj; si pasa un minuto sin lecturas, vuelve automáticamente a `Gastar (−1)`.
3. **Cámara frontal por defecto con conmutador Frontal / Trasera:**
   - `BarcodeCameraScanner` y `useScanner` aceptan `facingMode?: "environment" | "user"` (por defecto `"environment"`, manteniendo intacto `/scan`).
   - `/cocina` usa `"user"` por defecto (el iPad apoyado mirando hacia quien cocina) con efecto espejo CSS (`scale-x-[-1]`) solo visual, y permite alternar a `"environment"` (por si la cámara frontal del iPad antiguo tiene foco fijo demasiado lejos para códigos pequeños).
   - La cámara elegida en `/cocina` se recuerda en `localStorage` envuelto (`kitchenCamera`).
4. **Adaptado a Safari / iPadOS:**
   - El visor inactivo actúa como un **botón gigante táctil («Toca para activar el escáner»)** que en un único gesto desbloquea WebAudio (`prepareScanFeedback()`), pide Screen Wake Lock (`navigator.wakeLock`, si el navegador lo soporta) y arranca la cámara.
   - Todas las llamadas a `postScan` desde `/cocina` envían la cabecera `X-HomeStock-Source: device`.
5. **Respuesta grande para la encimera + atajo `+ A la lista`:**
   - La tarjeta de resultado permanece visible `KITCHEN_RESULT_MS = 5000` ms con tipografía grande, foto del producto, efecto (`−1 · quedan 2`, `Se acabó`, `+1 · ahora 5`) y botón grande **Deshacer**.
   - Cuando un escaneo en modo `consume` deja el producto en stock bajo o agotado (`low === true`, `quantity_after === 0` o `status === "already_empty"`), la tarjeta muestra además un botón grande **`+ A la lista`** (`POST /api/shopping-list`), cambiando a `✓ En la lista` al pulsarlo.
6. **Panel lateral de cocina:**
   - **Recientes:** historial de las últimas `KITCHEN_HISTORY_LIMIT = 5` lecturas de la sesión con botón `Deshacer` disponible en las acciones con `movement_id` no deshechas.
   - **Sin código (`CUSTOM-`):** botones táctiles grandes para los productos sin código de barras del inventario (`CUSTOM-` con stock > 0 en modo Gastar, o todos los `CUSTOM-` en modo Añadir), enviando `POST /api/scan` con `source = "device"` al tocar.

---

## Módulos, clases y hooks propuestos

| Módulo | Responsabilidad | API pública |
|---|---|---|
| `src/scanner/BarcodeCameraScanner.ts` | Motor de cámara continua con soporte de `facingMode` configurable. | `BarcodeCameraScannerOptions.facingMode?: CameraFacingMode`; `BarcodeCameraScanner.start(video)` / `stop()` |
| `src/scanner/wasmDetector.ts` | Fallback de detección para Safari/iPadOS basado en `barcode-detector` (`zxing-wasm` C++ en WebAssembly) con `.wasm` servido localmente. | `WASM_FORMATS`, `createWasmBarcodeDetector(log)` |
| `src/hooks/useScanner.ts` | Adaptador React alrededor de `BarcodeCameraScanner`. | `UseScannerOptions.facingMode?: CameraFacingMode`; `useScanner(onDetect, options)` |
| `src/utils/kitchenCamera.ts` | Persistencia envuelta en `localStorage` para la cámara preferida de `/cocina`. | `CameraFacingMode`, `DEFAULT_KITCHEN_CAMERA`, `readStoredKitchenCamera()`, `writeStoredKitchenCamera(facing)` |
| `src/hooks/useWakeLock.ts` | Solicita y libera `navigator.wakeLock` de forma segura en navegadores con o sin soporte. | `useWakeLock(active: boolean): boolean` |
| `src/hooks/useKitchenScan.ts` | Orquesta estado de `/cocina`: modo `consume`/`purchase` con auto-vuelta, escaneo `source="device"`, deshacer, `+ A la lista` e historial reciente. | `useKitchenScan(location): KitchenScanController` |
| `src/screens/Kitchen.tsx` + `src/screens/kitchen/*` | UI de quiosco responsive para iPad (`KitchenHeader`, `KitchenViewfinder`, `KitchenResultBanner`, `KitchenSidePanel`). | `Kitchen()` |

---

## Diagrama de secuencia

```mermaid
sequenceDiagram
    actor U as Usuario (cocina)
    participant K as Kitchen / useKitchenScan
    participant W as useWakeLock
    participant S as BarcodeCameraScanner
    participant API as homeStock API

    U->>K: Toca el visor ("Activar escáner")
    K->>K: prepareScanFeedback()
    K->>W: active = true (wakeLock.request)
    K->>S: start(video, facingMode="user")
    S-->>K: state = "scanning"

    U->>S: Pasa envase vacío delante de la cámara
    S-->>K: onDetect(ean)
    K->>API: POST /api/scan {ean, mode:"consume"} (X-HomeStock-Source: device)
    alt Éxito (stock llega a 0)
        API-->>K: 200 {status:"applied", quantity_after:0, low:true, movement_id:91}
        K->>K: playScanFeedback("success") + añadir a recientes
        K-->>U: Tarjeta grande "Se acabó" + [Deshacer] + [+ A la lista]
        opt Usuario pulsa "+ A la lista"
            U->>K: click "+ A la lista"
            K->>API: POST /api/shopping-list {ean, quantity:1}
            API-->>K: 201 Created
            K-->>U: Botón cambia a "✓ En la lista"
        end
        opt Usuario pulsa "Deshacer"
            U->>K: click "Deshacer"
            K->>API: POST /api/movements/91/undo
            API-->>K: 200 OK
            K-->>U: Estado "✓ Deshecho" + marca entrada en recientes
        end
    else Error de red / HTTP
        API-->>K: Error
        Note over K: console.warn("Kitchen scan failed: ...")
        K->>K: playScanFeedback("warning")
        K-->>U: Tarjeta de aviso "No se pudo registrar. Inténtalo de nuevo."
    end
```

---

## Observabilidad (ODD)

- **En el servidor (persistente):** cada escaneo desde `/cocina` deja un movimiento en `stock_movements` con `source = "device"`, distinguible en `GET /api/movements` frente a móvil (`scan`) y tickets (`ticket`).
- **En el cliente (diagnóstico):**
  - `BarcodeCameraScanner` registra en su log diagnóstico `getUserMedia OK (facingMode=...)`, `video.play OK`, y cualquier fallo de cámara.
  - Fallos de `postScan`, `undoMovement`, `addToShoppingList`, `localStorage` o `wakeLock` se registran con `console.warn` con contexto sin silenciar errores ni incluir PII.
  - Si `Diagnóstico del escáner` está activo en Ajustes, `/cocina` muestra las líneas de diagnóstico del escáner para depurar el iPad en casa.

---

## Criterios de aceptación

1. `/cocina` se renderiza a pantalla completa fuera de `AppShell` (sin `BottomNav`), con acceso desde `/settings`.
2. `/cocina` arranca siempre en modo **Gastar (`consume`)** en color `tertiary` (nunca verde), sin escribir ni modificar `scanMode` en `localStorage`.
3. Al cambiar a **Añadir (`purchase`)**, tras 60 s sin escaneos vuelve automáticamente a **Gastar (`consume`)**.
4. Cada lectura envía `POST /api/scan` con `X-HomeStock-Source: device`.
5. `/cocina` usa cámara frontal (`user`) por defecto y permite cambiar entre frontal y trasera (`environment`), recordando la preferencia en `kitchenCamera`.
6. La tarjeta de resultado permite **Deshacer** cualquier movimiento con `movement_id`, y muestra **`+ A la lista`** cuando un consumo deja el producto bajo/agotado o ya estaba agotado.
7. El panel de productos sin código (`CUSTOM-`) permite restar o añadir con un toque usando `POST /api/scan` (`source = "device"`).
8. `useWakeLock` activa el bloqueo de pantalla cuando la cámara escanea y falla en silencio (con `console.warn`) en navegadores sin soporte.
9. `cd frontend && npm run check` (TypeScript + Vitest) y `npm run build` pasan sin errores, sin romper ningún test existente de `/scan`.

---

## Fuera de alcance

- Lector hardware USB/Bluetooth HID o ESP32 de pared (H-01 queda para una iteración futura si la cámara del iPad 2015 se queda corta).
- Crear productos nuevos desconocidos desde `/cocina` (los desconocidos muestran aviso; se dan de alta desde `/scan` móvil o la skill de tickets).
- Configurar cantidades distintas de `±1` por toque en `/cocina`.

---

## Verificación (2026-12-06)

**Qué se implementó.** Ruta `/cocina` fuera de `AppShell`, soporte de `facingMode` en `BarcodeCameraScanner` / `useScanner`, preferencia `kitchenCamera`, `useWakeLock`, `useKitchenScan` (`source="device"`, auto-vuelta tras 60 s, deshacer, `+ A la lista` e historial de sesión), panel de toque rápido para `CUSTOM-` y acceso directo desde `/settings`.

**Cómo se comprobó.**

| Comprobación | Resultado |
|---|---|
| `cd frontend && npm run check` (`tsc --noEmit` + `vitest run`) | **50 ficheros, 571 tests en verde** (incluidos `Kitchen.test.tsx`, `kitchenCamera.test.ts`, `useWakeLock.test.tsx`, `Settings.test.tsx` y los 27 + 22 tests previos de `/scan`) |
| `cd frontend && npm run build` (`tsc -b && vite build`) | Verde (`dist/` y Service Worker PWA generados) |
| Prueba física en iPad Pro 2015 en `https://192.168.95.50/cocina` | Confirmado escaneo con cámara trasera; sustituido el fallback `@zxing/library` por `barcode-detector` (`zxing-wasm` local sin CDN) + guarda `videoWidth === 0` + `willReadFrequently` para mejorar detección en Safari y exprimir la cámara frontal |
