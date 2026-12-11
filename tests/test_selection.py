from datetime import date, datetime

from app.immich import Photo
from app.selection import in_range, matches, merge_any, window_for


def test_in_range_is_inclusive_with_open_ends():
    a, b = date(2020, 1, 1), date(2020, 1, 31)
    assert in_range(a, a, b) and in_range(b, a, b)
    assert not in_range(date(2019, 12, 31), a, b) and not in_range(date(2020, 2, 1), a, b)
    assert in_range(date(1990, 1, 1), None, b) and in_range(date(2030, 1, 1), a, None) and in_range(date(2030, 1, 1), None, None)


def test_window_is_padded_by_a_day_and_covers_the_whole_end_day():
    assert window_for(date(2020, 1, 1), date(2020, 1, 31)) == ("2019-12-31T00:00:00Z", "2020-02-02T00:00:00Z")
    assert window_for(None, None) == (None, None)


def test_merge_any_keeps_first_appearance_without_duplicates():
    p = lambda i: Photo(i, None, datetime(2020, 1, 1))
    assert [x.id for x in merge_any([[p("a"), p("b")], [p("b"), p("c")], [p("a")]])] == ["a", "b", "c"]


def test_matches_semantics():
    assert matches({"a"}, [], "together") and matches(set(), [], "any")
    assert matches({"a", "b", "c"}, ["a", "b"], "together") and not matches({"a"}, ["a", "b"], "together")
    assert matches({"b"}, ["a", "b"], "any") and not matches({"c"}, ["a", "b"], "any")
