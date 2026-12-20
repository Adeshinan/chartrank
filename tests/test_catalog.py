"""Tests for the chart catalog (sections 6.1 and 6.2 of the specification)."""

import pytest

from chartrank.catalog import (
    CATALOG,
    DONUT_MAX_SLICES,
    INTENTS,
    allowed,
    candidates,
    plot_type,
    possible_intents,
    single_plot_type,
)

# ---------------------------------------------------------------------------
# From semantic type (what the profiler sees) to plot type (how to draw it)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("semantic_type", "n_distinct", "expected"),
    [
        ("continuous", 248, "numeric"),
        ("discrete", 3, "category"),  # Pclass: few values, drawn by group
        ("discrete", 10, "category"),  # the limit is included
        ("discrete", 15, "numeric"),  # many values: drawn as numbers
        ("category", 3, "category"),
        ("ordinal", 3, "category"),
        ("high_cardinality", 147, "category"),  # top N handled by guard rules
        ("boolean", 2, "boolean"),
        ("date", 365, "date"),
        ("id", 891, None),  # never drawn
        ("text", 891, None),
        ("empty", 0, None),
        ("constant", 1, None),
    ],
)
def test_plot_type(semantic_type: str, n_distinct: int, expected: str | None) -> None:
    assert plot_type(semantic_type, n_distinct) == expected


@pytest.mark.parametrize(
    ("semantic_type", "n_distinct", "expected"),
    [
        ("continuous", 248, "numeric"),
        ("category", 3, "category"),
        ("category", 10, "category"),
        ("category", 11, "many_categories"),  # alone: top 10 bars
        ("high_cardinality", 147, "many_categories"),
        ("discrete", 3, "category"),  # Pclass alone: bars
        ("ordinal", 3, "ordinal"),  # natural order kept
        ("ordinal", 12, "many_categories"),
        ("boolean", 2, "boolean"),
        ("date", 365, "date"),
        ("id", 891, None),
    ],
)
def test_single_plot_type(
    semantic_type: str, n_distinct: int, expected: str | None
) -> None:
    assert single_plot_type(semantic_type, n_distinct) == expected


# ---------------------------------------------------------------------------
# The rows of section 6.1 (one variable), ★ first
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        (
            ("numeric", None, "distribution"),
            ["histogram", "box_single", "violin_single", "density", "ecdf"],
        ),
        (("category", None, "distribution"), ["bar_sorted", "bar_100"]),
        (("category", None, "composition"), ["bar_sorted", "bar_100", "donut"]),
        (("many_categories", None, "distribution"), ["bar_top", "treemap"]),
        (("ordinal", None, "distribution"), ["bar_ordered", "bar_cumulative"]),
        (("boolean", None, "composition"), ["bar_100", "bar_sorted", "donut"]),
        (("date", None, "trend"), ["count_line", "count_bar_period"]),
    ],
)
def test_one_variable_rows(key: tuple[str, None, str], expected: list[str]) -> None:
    assert list(CATALOG[key]) == expected


def test_donut_is_never_the_recommendation() -> None:
    # decision of 15 Dec 2026: a proposal only, the bars stay ★
    for kinds in CATALOG.values():
        assert kinds[0] != "donut"


def test_donut_has_at_most_5_slices() -> None:
    assert DONUT_MAX_SLICES == 5
    assert allowed("donut", 5)
    assert not allowed("donut", 6)
    assert allowed("bar_sorted", 50)


# ---------------------------------------------------------------------------
# The 7 rows of section 6.2, in the specification's order (★ first)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        (("category", "numeric", "compare"), ["box", "violin", "bar_median", "strip"]),
        (
            ("category", "numeric", "distribution"),
            ["density_by_group", "histogram_overlay"],
        ),
        (
            ("numeric", "numeric", "relationship"),
            ["scatter", "density_heatmap", "scatter_trend"],
        ),
        (
            ("category", "category", "compare"),
            ["grouped_bar", "stacked_bar_100", "count_heatmap"],
        ),
        (
            ("category", "category", "composition"),
            ["grouped_bar", "stacked_bar_100", "count_heatmap"],
        ),
        (("date", "numeric", "trend"), ["line_rolling", "line", "area"]),
        (
            ("date", "category", "composition"),
            ["stacked_area_100", "stacked_bar_period"],
        ),
        (
            ("numeric", "boolean", "compare"),
            ["rate_by_bin", "box_by_class", "histogram_by_class"],
        ),
    ],
)
def test_catalog_rows(key: tuple[str, str, str], expected: list[str]) -> None:
    assert list(CATALOG[key]) == expected


def test_every_row_has_1_to_5_candidates() -> None:
    for key, kinds in CATALOG.items():
        assert 1 <= len(kinds) <= 5, key


def test_every_intent_in_catalog_is_known() -> None:
    assert {intent for _, _, intent in CATALOG} <= set(INTENTS)


# ---------------------------------------------------------------------------
# Lookup helpers
# ---------------------------------------------------------------------------


def test_candidates_found() -> None:
    assert candidates("category", "numeric", "compare")[0] == "box"


def test_boolean_falls_back_to_category() -> None:
    # Survived (boolean) vs Fare (numeric): same charts as category vs numeric
    assert candidates("boolean", "numeric", "compare") == candidates(
        "category", "numeric", "compare"
    )


def test_ordinal_alone_falls_back_to_category() -> None:
    assert (
        candidates("ordinal", None, "composition")
        == CATALOG[("category", None, "composition")]
    )


def test_one_variable_lookup() -> None:
    assert candidates("numeric", None, "distribution")[0] == "histogram"
    assert candidates("numeric", None, "compare") == ()


def test_candidates_not_found_is_empty() -> None:
    assert candidates("category", "numeric", "trend") == ()


def test_possible_intents() -> None:
    # in the order of INTENTS (EF-20)
    assert possible_intents("category", "numeric") == ["distribution", "compare"]
    assert possible_intents("date", "numeric") == ["trend"]
    assert possible_intents("date", "date") == []
    assert possible_intents("category", None) == ["distribution", "composition"]
    assert possible_intents("date", None) == ["trend"]
