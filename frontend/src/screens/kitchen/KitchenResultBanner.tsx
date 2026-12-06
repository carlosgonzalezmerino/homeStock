import { Button, ProductThumbnail } from "@/components";
import { shouldOfferShoppingList, type KitchenBannerState } from "@/hooks";
import { describeScan } from "@/utils/scanMessages";

/** Props accepted by {@link KitchenResultBanner}. */
interface KitchenResultBannerProps {
  banner: KitchenBannerState;
  onUndo: (movementId: number, name: string) => void;
  onAddToList: (ean: string) => void;
}

/**
 * Large, counter-readable scan outcome card with Undo and "+ A la lista" actions.
 *
 * @param props - Active banner state and action callbacks.
 * @returns The result banner.
 */
export function KitchenResultBanner({ banner, onUndo, onAddToList }: KitchenResultBannerProps) {
  if (banner.kind === "error") {
    return (
      <div
        role="alert"
        className="rounded-xl border-l-4 border-l-tertiary bg-surface-container-high p-5 text-body-lg text-error shadow-md"
      >
        {banner.message}
      </div>
    );
  }
  if (banner.kind === "undone") {
    return (
      <div role="status" className="rounded-xl bg-surface-container-high p-5 text-body-lg text-on-surface shadow-md">
        ✓ Deshecho · {banner.name}
      </div>
    );
  }
  return <KitchenScanOutcome banner={banner} onUndo={onUndo} onAddToList={onAddToList} />;
}

/** Props accepted by {@link KitchenScanOutcome}. */
interface KitchenScanOutcomeProps {
  banner: Extract<KitchenBannerState, { kind: "result" }>;
  onUndo: (movementId: number, name: string) => void;
  onAddToList: (ean: string) => void;
}

/**
 * Renders a successful or warning scan result with thumbnail, stock copy and quick buttons.
 *
 * @param props - Result banner data and callbacks.
 * @returns Outcome card.
 */
function KitchenScanOutcome({ banner, onUndo, onAddToList }: KitchenScanOutcomeProps) {
  const { result, addedToList } = banner;
  const text = describeScan(result);
  const borderClass = text.tone === "warning" ? "border-l-4 border-l-tertiary" : "border-l-4 border-l-primary";
  const showListButton = shouldOfferShoppingList(result);

  return (
    <div
      role="status"
      className={`flex flex-wrap items-center gap-4 rounded-xl bg-surface-container-high p-5 shadow-md ${borderClass}`}
    >
      <ProductThumbnail imageUrl={result.image_url} alt={text.title} placeholderIcon="grocery" sizeClass="h-14 w-14" />
      <div className="min-w-0 flex-1">
        <p className="truncate text-heading-sm text-on-surface">{text.title}</p>
        <p className="text-body-lg text-on-surface-variant">{text.detail}</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {showListButton && (
          <Button
            variant={addedToList ? "ghost" : "primary"}
            size="md"
            disabled={addedToList}
            onClick={() => onAddToList(result.ean)}
          >
            {addedToList ? "✓ En la lista" : "+ A la lista"}
          </Button>
        )}
        {result.movement_id != null && (
          <Button variant="ghost" size="md" onClick={() => onUndo(result.movement_id!, text.title)}>
            Deshacer
          </Button>
        )}
      </div>
    </div>
  );
}
