"""Deterministic line aggregation, matching and heuristics for receipts."""

from difflib import SequenceMatcher

from homestock_ticket.constants import (
    ACTION_IGNORE,
    ACTION_MAP,
    AMBIGUOUS_MATCH_THRESHOLD,
    BRAND_NOISE_WORDS,
    DEFAULT_LOCATION,
    DEFAULT_MULTIPLIER,
    EXACT_MATCH_THRESHOLD,
    FREEZER_KEYWORDS,
    FREEZER_LOCATION,
    KNOWN_BRANDS,
    MAX_CANDIDATES,
    MULTIPACK_BEVERAGE_KEYWORDS,
    MULTIPACK_BEVERAGE_PRICE_THRESHOLD,
    MULTIPACK_CANNED_KEYWORDS,
    MULTIPACK_CANNED_PRICE_THRESHOLD,
    MULTIPACK_EGG_KEYWORD,
    MULTIPACK_GENERIC_PRICE_THRESHOLD,
    MULTIPACK_KEYWORDS,
    NON_FOOD_KEYWORDS,
    PRICE_SPLIT_RATIO,
    QUANTITY_DECIMALS,
    STATUS_AMBIGUOUS,
    STATUS_IGNORED,
    STATUS_MATCHED,
    STATUS_NEW,
    STOP_WORDS,
    SUBSET_TOKEN_MIN_OVERLAP,
)
from homestock_ticket.models import (
    CatalogProduct,
    InventoryEntry,
    MatchCandidate,
    PlannedItem,
    TicketLine,
)
from homestock_ticket.storage import AliasStore, normalize_key


def _significant_tokens(text: str) -> set[str]:
    normalized = normalize_key(text)
    return {
        token
        for token in normalized.split()
        if len(token) > 1 and token not in STOP_WORDS and token not in BRAND_NOISE_WORDS
    }


def _score_similarity(raw_name: str, candidate_name: str) -> float:
    norm_raw = normalize_key(raw_name)
    norm_cand = normalize_key(candidate_name)
    if not norm_raw or not norm_cand:
        return 0.0
    if norm_raw == norm_cand:
        return 1.0
    raw_tokens = _significant_tokens(raw_name)
    cand_tokens = _significant_tokens(candidate_name)
    if not raw_tokens or not cand_tokens:
        return round(SequenceMatcher(None, norm_raw, norm_cand).ratio(), 3)
    overlap = raw_tokens & cand_tokens
    union = raw_tokens | cand_tokens
    jaccard = len(overlap) / len(union)
    containment = len(overlap) / min(len(raw_tokens), len(cand_tokens))
    seq_ratio = SequenceMatcher(None, norm_raw, norm_cand).ratio()
    base = 0.45 * jaccard + 0.35 * containment + 0.20 * seq_ratio
    if len(overlap) >= SUBSET_TOKEN_MIN_OVERLAP and containment == 1.0:
        base = max(base, 0.88)
    return round(min(base, 0.99), 3)


def _round_qty(value: float) -> float:
    return round(value, QUANTITY_DECIMALS)


class ProductMatcher:
    """Aggregates receipt lines and classifies them against HomeStock data."""

    def aggregate_lines(self, lines: list[TicketLine]) -> list[TicketLine]:
        """Merges duplicate lines sharing name and compatible unit price.

        Lines with the same description whose unit prices differ by at least
        `PRICE_SPLIT_RATIO` (e.g. loose brick vs 6-pack) are kept separate.

        Args:
            lines: Raw receipt lines extracted from the receipt.

        Returns:
            Aggregated list preserving first-seen order with summed quantities/prices.
        """
        buckets: list[tuple[str, TicketLine]] = []
        for line in lines:
            key = normalize_key(line.raw_name)
            if not key:
                continue
            merged = False
            for idx, (existing_key, existing_line) in enumerate(buckets):
                if existing_key == key and self._prices_compatible(existing_line, line):
                    buckets[idx] = (existing_key, self._merge_pair(existing_line, line))
                    merged = True
                    break
            if not merged:
                buckets.append((key, line))
        return [line for _, line in buckets]

    @staticmethod
    def _prices_compatible(first: TicketLine, second: TicketLine) -> bool:
        if (
            first.total_price is None
            or second.total_price is None
            or first.quantity <= 0
            or second.quantity <= 0
        ):
            return True
        p1 = first.total_price / first.quantity
        p2 = second.total_price / second.quantity
        low, high = min(p1, p2), max(p1, p2)
        if low <= 0:
            return True
        return (high / low) < PRICE_SPLIT_RATIO

    def is_non_food_default_ignore(self, raw_name: str) -> bool:
        """Checks whether a line matches default non-food or fee keywords.

        Args:
            raw_name: Raw description from the receipt.

        Returns:
            True when the item should be proposed as ignored by default.
        """
        normalized = normalize_key(raw_name)
        return any(keyword in normalized for keyword in NON_FOOD_KEYWORDS)

    def suggest_location(self, raw_name: str) -> str:
        """Suggests `freezer` or `pantry` for a newly discovered product.

        Args:
            raw_name: Raw description from the receipt.

        Returns:
            Either `"freezer"` or `"pantry"`.
        """
        normalized = normalize_key(raw_name)
        if any(keyword in normalized for keyword in FREEZER_KEYWORDS):
            return FREEZER_LOCATION
        return DEFAULT_LOCATION

    def detect_multipack_hint(self, line: TicketLine) -> str | None:
        """Detects clues that a receipt line represents a multipack or dozen.

        Args:
            line: Aggregated receipt line.

        Returns:
            Human-readable warning message if a multipack is suspected, else None.
        """
        normalized = normalize_key(line.raw_name)
        if any(keyword in normalized for keyword in MULTIPACK_KEYWORDS):
            return "El nombre sugiere un pack: revisa multiplicador"
        if MULTIPACK_EGG_KEYWORD in normalized:
            return "Huevos: comprueba si cuentas por docena (x1) o por huevos (x6/x12)"
        if line.total_price is None or line.quantity <= 0:
            return None
        unit_price = line.total_price / line.quantity
        return self._price_multipack_hint(normalized, unit_price)

    @staticmethod
    def _price_multipack_hint(normalized: str, unit_price: float) -> str | None:
        if (
            any(kw in normalized for kw in MULTIPACK_CANNED_KEYWORDS)
            and unit_price >= MULTIPACK_CANNED_PRICE_THRESHOLD
        ):
            return f"PVP unitario alto ({unit_price:.2f} €): posible pack de latas"
        if (
            any(kw in normalized for kw in MULTIPACK_BEVERAGE_KEYWORDS)
            and unit_price >= MULTIPACK_BEVERAGE_PRICE_THRESHOLD
        ):
            return (
                f"PVP unitario alto ({unit_price:.2f} €): posible pack de bricks/latas"
            )
        if unit_price >= MULTIPACK_GENERIC_PRICE_THRESHOLD:
            return f"PVP unitario alto ({unit_price:.2f} €): comprueba si es multipack"
        return None

    def detect_brand_conflict(
        self, raw_name: str, candidate_brand: str | None
    ) -> str | None:
        """Detects when the receipt names a different brand than the candidate.

        Args:
            raw_name: Raw item description from the receipt.
            candidate_brand: Brand stored in HomeStock for the candidate product.

        Returns:
            Warning message describing the brand mismatch, or None if compatible.
        """
        if not candidate_brand:
            return None
        norm_raw = normalize_key(raw_name)
        norm_cand = normalize_key(candidate_brand)
        ticket_brands = {b for b in KNOWN_BRANDS if normalize_key(b) in norm_raw}
        if not ticket_brands:
            return None
        cand_brands = {b for b in KNOWN_BRANDS if normalize_key(b) in norm_cand}
        if cand_brands and ticket_brands.isdisjoint(cand_brands):
            brands_text = ", ".join(sorted(ticket_brands))
            return (
                f"Conflicto de marca: ticket ({brands_text}) "
                f"vs catalogo ({candidate_brand})"
            )
        return None

    def classify_line(
        self,
        line: TicketLine,
        store: str,
        aliases: AliasStore,
        inventory: list[InventoryEntry],
        catalog_candidates: list[CatalogProduct],
        shopping_eans: set[str],
    ) -> PlannedItem:
        """Classifies one aggregated line into matched, ambiguous, new, or ignored.

        Args:
            line: Aggregated receipt line.
            store: Store identifier (e.g. `mercadona`).
            aliases: Learned alias store.
            inventory: Current tracked inventory entries.
            catalog_candidates: Additional untracked catalogue search matches.
            shopping_eans: Set of EANs currently on the shopping list.

        Returns:
            Classified `PlannedItem` with stock preview and candidates.
        """
        inventory_by_ean = {item.ean: item for item in inventory}
        rule = aliases.find(store, line.raw_name)
        if rule is not None:
            return self._from_alias(line, rule, inventory_by_ean, shopping_eans)
        if self.is_non_food_default_ignore(line.raw_name):
            return self._build_ignored(
                line, "No alimentacion / gasto (ignorar por defecto)"
            )
        candidates = self._rank_candidates(line.raw_name, inventory, catalog_candidates)
        return self._from_candidates(line, candidates, shopping_eans)

    def _from_alias(
        self,
        line: TicketLine,
        rule: object,
        inventory_by_ean: dict[str, InventoryEntry],
        shopping_eans: set[str],
    ) -> PlannedItem:
        if rule.action == ACTION_IGNORE:
            return self._build_ignored(line, "Alias guardado: ignorar")
        if rule.action == ACTION_MAP and rule.ean:
            inv = inventory_by_ean.get(rule.ean)
            delta = _round_qty(line.quantity * rule.multiplier)
            current = inv.quantity if inv else 0.0
            return PlannedItem(
                raw_name=line.raw_name,
                normalized_key=normalize_key(line.raw_name),
                status=STATUS_MATCHED,
                ticket_quantity=line.quantity,
                multiplier=rule.multiplier,
                delta=delta,
                total_price=line.total_price,
                matched_ean=rule.ean,
                matched_name=inv.name if inv else rule.ean,
                current_stock=current if inv else None,
                new_stock=_round_qty(current + delta),
                location=(inv.location or DEFAULT_LOCATION)
                if inv
                else self.suggest_location(line.raw_name),
                in_shopping_list=rule.ean in shopping_eans,
                reason="Alias aprendido",
            )
        return self._build_new(line)

    def _from_candidates(
        self,
        line: TicketLine,
        candidates: list[MatchCandidate],
        shopping_eans: set[str],
    ) -> PlannedItem:
        hint = self.detect_multipack_hint(line)
        if not candidates:
            return self._build_new(line, hint)
        top = candidates[0]
        second_score = candidates[1].score if len(candidates) > 1 else 0.0
        brand_conflict = self.detect_brand_conflict(line.raw_name, top.brand)
        is_confident = (
            top.score >= EXACT_MATCH_THRESHOLD
            and (top.score - second_score) >= 0.08
            and brand_conflict is None
        )
        if is_confident and hint is None:
            return self._build_matched_candidate(line, top, shopping_eans)
        return PlannedItem(
            raw_name=line.raw_name,
            normalized_key=normalize_key(line.raw_name),
            status=STATUS_AMBIGUOUS,
            ticket_quantity=line.quantity,
            multiplier=DEFAULT_MULTIPLIER,
            delta=_round_qty(line.quantity),
            total_price=line.total_price,
            matched_ean=top.ean,
            matched_name=top.name,
            current_stock=top.current_stock,
            new_stock=_round_qty((top.current_stock or 0.0) + line.quantity),
            location=top.location or self.suggest_location(line.raw_name),
            in_shopping_list=top.ean in shopping_eans,
            multipack_hint=hint,
            candidates=candidates,
            reason=brand_conflict or hint or f"Coincidencia parcial ({top.score:.2f})",
        )

    def _build_matched_candidate(
        self, line: TicketLine, top: MatchCandidate, shopping_eans: set[str]
    ) -> PlannedItem:
        delta = _round_qty(line.quantity)
        current = top.current_stock if top.tracked else None
        return PlannedItem(
            raw_name=line.raw_name,
            normalized_key=normalize_key(line.raw_name),
            status=STATUS_MATCHED,
            ticket_quantity=line.quantity,
            multiplier=DEFAULT_MULTIPLIER,
            delta=delta,
            total_price=line.total_price,
            matched_ean=top.ean,
            matched_name=top.name,
            current_stock=current,
            new_stock=_round_qty((current or 0.0) + delta),
            location=top.location or self.suggest_location(line.raw_name),
            in_shopping_list=top.ean in shopping_eans,
            reason=f"Coincidencia directa ({top.score:.2f})",
        )

    def _build_ignored(self, line: TicketLine, reason: str) -> PlannedItem:
        return PlannedItem(
            raw_name=line.raw_name,
            normalized_key=normalize_key(line.raw_name),
            status=STATUS_IGNORED,
            ticket_quantity=line.quantity,
            multiplier=DEFAULT_MULTIPLIER,
            delta=0.0,
            total_price=line.total_price,
            reason=reason,
        )

    def _build_new(self, line: TicketLine, hint: str | None = None) -> PlannedItem:
        return PlannedItem(
            raw_name=line.raw_name,
            normalized_key=normalize_key(line.raw_name),
            status=STATUS_NEW,
            ticket_quantity=line.quantity,
            multiplier=DEFAULT_MULTIPLIER,
            delta=_round_qty(line.quantity),
            total_price=line.total_price,
            location=self.suggest_location(line.raw_name),
            multipack_hint=hint,
            reason="Sin coincidencia en catalogo",
        )

    def _rank_candidates(
        self,
        raw_name: str,
        inventory: list[InventoryEntry],
        catalog_candidates: list[CatalogProduct],
    ) -> list[MatchCandidate]:
        scored: dict[str, MatchCandidate] = {}
        for item in inventory:
            score = _score_similarity(raw_name, item.name)
            if score >= AMBIGUOUS_MATCH_THRESHOLD:
                scored[item.ean] = MatchCandidate(
                    ean=item.ean,
                    name=item.name,
                    brand=item.brand,
                    score=score,
                    tracked=True,
                    current_stock=item.quantity,
                    location=item.location,
                )
        for prod in catalog_candidates:
            if prod.ean in scored:
                continue
            score = _score_similarity(raw_name, prod.name)
            if score >= AMBIGUOUS_MATCH_THRESHOLD:
                scored[prod.ean] = MatchCandidate(
                    ean=prod.ean,
                    name=prod.name,
                    brand=prod.brand,
                    score=score,
                    tracked=False,
                )
        ordered = sorted(
            scored.values(), key=lambda c: (c.score, c.tracked), reverse=True
        )
        return ordered[:MAX_CANDIDATES]

    @staticmethod
    def _merge_pair(first: TicketLine, second: TicketLine) -> TicketLine:
        total_price = None
        if first.total_price is not None or second.total_price is not None:
            total_price = _round_qty(
                (first.total_price or 0.0) + (second.total_price or 0.0)
            )
        weight_kg = None
        if first.weight_kg is not None or second.weight_kg is not None:
            weight_kg = round((first.weight_kg or 0.0) + (second.weight_kg or 0.0), 3)
        return TicketLine(
            raw_name=first.raw_name,
            quantity=_round_qty(first.quantity + second.quantity),
            total_price=total_price,
            weight_kg=weight_kg,
        )
