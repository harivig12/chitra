"""Which photos suit the chosen people and dates. Pure, no I/O."""
from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from datetime import date, datetime, timedelta, timezone
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .immich import Photo


def in_range(day: date, date_from: date | None, date_to: date | None) -> bool:
    """Both ends are inclusive; a missing end is open."""
    return (date_from is None or day >= date_from) and (date_to is None or day <= date_to)


def _instant(day: date) -> str:
    return datetime(day.year, day.month, day.day, tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


def window_for(date_from: date | None, date_to: date | None) -> tuple[str | None, str | None]:
    """(takenAfter, takenBefore) for Immich. Immich compares real instants, so each end is padded by a day
    (the exact day is then checked with `in_range` on the photo's wall-clock date). The end covers all of date_to."""
    after = _instant(date_from - timedelta(days=1)) if date_from else None
    before = _instant(date_to + timedelta(days=2)) if date_to else None
    return after, before


def merge_any(batches: Iterable[Sequence[Photo]]) -> list[Photo]:
    """Every photo once, in order of first appearance."""
    seen: set[str] = set()
    out: list[Photo] = []
    for batch in batches:
        for p in batch:
            if p.id not in seen:
                seen.add(p.id)
                out.append(p)
    return out


def matches(photo_people: Collection[str], chosen: Collection[str], mode: str) -> bool:
    """together: every chosen person is on the photo. any: at least one is. Nobody chosen: every photo."""
    if not chosen:
        return True
    have = set(photo_people)
    return set(chosen) <= have if mode == "together" else bool(set(chosen) & have)
