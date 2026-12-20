"""Tests of the guard rules (task 2.4, EF-30 to EF-35, sections 6.3 and 6.4).

For each rule: a case that triggers it and a case that does not.
"""

import itertools

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import pytest

import chartrank as cr
from chartrank import guards
from chartrank.guards import RULES, Context, apply_guards
from chartrank.profile import profile
from chartrank.recommend import recommend
from chartrank.render.plotly import render
from chartrank.spec import ChartSpec


def context(df: pd.DataFrame, plot_types: dict[str, str]) -> Context:
    p = profile(df)
    return Context(p.data, p, plot_types)


def kinds(specs: list[ChartSpec]) -> list[str]:
    return [spec.kind for spec in specs]


def spec(kind: str, x: str, y: str | None = None, intent: str = "compare") -> ChartSpec:
    return ChartSpec(kind=kind, x=x, y=y, intent=intent)


# ---------------------------------------------------------------------------
# The order of the rules
# ---------------------------------------------------------------------------


def test_rules_run_in_the_documented_order() -> None:
    assert [rule.__name__ for rule in RULES] == [
        "forbidden",
        "top_n",
        "natural_order",
        "skewed_log",
        "overplotting",
        "small_n",
        "imbalanced",
        "missing_note",
    ]


# ---------------------------------------------------------------------------
# forbidden (EF-35, section 6.4)
# ---------------------------------------------------------------------------


def test_forbidden_kinds_are_removed() -> None:
    df = pd.DataFrame({"a": list("abc") * 10})
    ctx = context(df, {"a": "category"})
    specs = [spec("bar_sorted", "a"), spec("pie3d", "a"), spec("dual_axis", "a")]
    assert kinds(guards.forbidden(specs, ctx)) == ["bar_sorted"]


@pytest.mark.parametrize(("n_values", "kept"), [(5, True), (6, False)])
def test_donut_has_at_most_5_slices(n_values: int, kept: bool) -> None:
    df = pd.DataFrame({"a": [f"v{i}" for i in range(n_values)] * 6})
    ctx = context(df, {"a": "category"})
    result = guards.forbidden([spec("donut", "a", intent="composition")], ctx)
    assert (kinds(result) == ["donut"]) is kept


def test_never_a_donut_of_6_slices() -> None:
    """Whatever the column and the intent, no donut with more than 5 slices."""
    df = pd.DataFrame(
        {f"c{n}": [f"v{i % n}" for i in range(60)] for n in range(2, 13)}
        | {"flag": [i % 2 for i in range(60)]}
    )
    for column, intent in itertools.product(df.columns, [None, "composition"]):
        try:
            charts = recommend(df, column, intent=intent)
        except ValueError:  # no composition chart for 11 categories or more
            continue
        for chart in charts:
            if chart.kind == "donut":
                assert df[column].nunique() <= 5, column


# ---------------------------------------------------------------------------
# top_n (EF-31)
# ---------------------------------------------------------------------------


def test_top_n_keeps_10_categories(titanic: pd.DataFrame) -> None:
    specs = recommend(titanic, "Cabin", "Fare", "compare")
    assert specs[0].get("top_n") == [("x", 10)]
    assert "Top 10 of the 147 values of Cabin" in specs[0].notes[0]
    figure = render(specs[0], profile(titanic[["Cabin", "Fare"]]).data)
    assert any(label.startswith("Other") for label in figure.data[0].x)
    # the 10 groups kept are each under 5 % of the 204 cabins known; "Other" is not
    assert specs[0].cautions[0].startswith("10 groups of Cabin hold under 5%")


def test_top_n_not_needed_for_few_categories(titanic: pd.DataFrame) -> None:
    assert not recommend(titanic, "Embarked", "Fare", "compare")[0].get("top_n")


# ---------------------------------------------------------------------------
# natural_order (EF-33)
# ---------------------------------------------------------------------------


def test_days_follow_the_calendar() -> None:
    bills = np.linspace(5.5, 50.5, 40)
    df = pd.DataFrame({"day": ["Sun", "Thur", "Sat", "Fri"] * 10, "bill": bills})
    specs = recommend(df, "day", "bill", "compare")
    assert specs[0].get("order") == [("x", ("Thur", "Fri", "Sat", "Sun"))]


def test_french_months_follow_the_calendar() -> None:
    values = np.linspace(0.5, 9.5, 30)
    df = pd.DataFrame({"mois": ["mars", "janvier", "février"] * 10, "v": values})
    order = recommend(df, "mois", "v", "compare")[0].get("order")
    assert order == [("x", ("janvier", "février", "mars"))]


def test_declared_order_wins(titanic: pd.DataFrame) -> None:
    dictionary = {"columns": {"Embarked": {"order": ["Q", "C", "S"]}}}
    specs = recommend(titanic, "Embarked", "Fare", "compare", dictionary=dictionary)
    assert specs[0].get("order") == [("x", ("Q", "C", "S"))]


def test_labels_otherwise_by_frequency(titanic: pd.DataFrame) -> None:
    specs = recommend(titanic, "Embarked", "Fare", "compare")
    assert specs[0].get("order") == [("x", ("S", "C", "Q"))]
    figure = render(specs[0], titanic)
    assert list(figure.layout.xaxis.categoryarray) == ["S", "C", "Q"]


def test_numbers_keep_their_order(titanic: pd.DataFrame) -> None:
    # Pclass: no transform, the renderer sorts 1 < 2 < 3
    assert not recommend(titanic, "Pclass", "Fare", "compare")[0].get("order")


def test_order_with_top_n_puts_other_last(titanic: pd.DataFrame) -> None:
    order = recommend(titanic, "Cabin", "Fare", "compare")[0].get("order")
    assert order[0][1][-1] == "Other"
    assert len(order[0][1]) == 11


def test_ordered_categories_in_a_one_variable_bar() -> None:
    df = pd.DataFrame({"day": ["Sun"] * 5 + ["Mon"] * 2 + ["Wed"] * 3})
    chart = cr.suggest(df, "day", intent="distribution").best
    assert list(chart.figure.data[0].x) == ["Mon", "Wed", "Sun"]


# ---------------------------------------------------------------------------
# skewed_log (EF-30)
# ---------------------------------------------------------------------------


def test_titanic_fare_by_class_gets_a_log_scale_and_the_box(
    titanic: pd.DataFrame,
) -> None:
    specs = recommend(titanic, "Pclass", "Fare", "compare")
    assert specs[0].kind == "box"
    assert specs[0].get("log") == [("y",)]
    assert any("log scale" in note for note in specs[0].notes)
    assert any("15 values of Fare equal to 0" in note for note in specs[0].notes)
    assert not [s for s in specs if s.kind == "bar_median"][0].get("log")  # bars
    figure = render(specs[0], titanic)
    assert figure.layout.yaxis.type == "log"
    assert figure.layout.title.text.endswith("(log scale)")


def test_box_comes_first_when_the_log_applies() -> None:
    specs = [spec("violin", "g", "v"), spec("box", "g", "v")]
    df = pd.DataFrame({"g": ["a", "b"] * 50, "v": np.geomspace(1, 1e6, 100)})
    ctx = context(df, {"g": "category", "v": "numeric"})
    assert kinds(guards.skewed_log(specs, ctx)) == ["box", "violin"]


def test_no_log_for_a_symmetric_column(titanic: pd.DataFrame) -> None:
    assert not recommend(titanic, "Pclass", "Age", "compare")[0].get("log")


def test_no_log_with_negative_values() -> None:
    values = np.geomspace(1, 1e6, 100)
    values[0] = -5
    df = pd.DataFrame({"g": ["a", "b"] * 50, "v": values})
    assert not recommend(df, "g", "v", "compare")[0].get("log")


def test_no_log_with_too_many_zeros() -> None:
    values = np.geomspace(1, 1e6, 100)
    values[:10] = 0  # 10 % of zeros: they would vanish from a log scale
    df = pd.DataFrame({"g": ["a", "b"] * 50, "v": values})
    assert not recommend(df, "g", "v", "compare")[0].get("log")


def test_log_on_the_right_axis_of_a_scatter(titanic: pd.DataFrame) -> None:
    best = recommend(titanic, "Age", "Fare", "relationship")[0]
    assert best.get("log") == [("y",)]  # Fare is skewed, Age is not


# ---------------------------------------------------------------------------
# overplotting (EF-32)
# ---------------------------------------------------------------------------


def big(n: int) -> pd.DataFrame:
    i = np.arange(n)
    return pd.DataFrame({"a": (i * 7919) % 1000 / 10, "b": (i * 104729) % 997 / 10})


def test_many_points_make_the_2d_histogram_the_best() -> None:
    specs = recommend(big(6000), "a", "b", "relationship")
    assert specs[0].kind == "density_heatmap"
    scatter = [s for s in specs if s.kind == "scatter"][0]
    assert scatter.get("opacity") == [(0.3,)]
    figure = render(scatter, big(6000))
    assert figure.data[0].marker.opacity == 0.3


def test_few_points_keep_the_scatter() -> None:
    specs = recommend(big(1000), "a", "b", "relationship")
    assert specs[0].kind == "scatter"
    assert not specs[0].get("opacity")


def test_overplotting_ignores_one_variable_charts() -> None:
    df = pd.DataFrame({"a": range(6000)})
    ctx = context(df, {"a": "numeric"})
    specs = [spec("histogram", "a", intent="distribution")]
    assert guards.overplotting(specs, ctx) == specs


# ---------------------------------------------------------------------------
# small_n
# ---------------------------------------------------------------------------


def test_few_rows_show_every_point() -> None:
    df = pd.DataFrame({"g": ["a", "b"] * 10, "v": np.linspace(0.5, 9.5, 20)})
    specs = recommend(df, "g", "v", "compare")
    assert specs[0].kind == "strip"
    assert specs[0].notes == ("Only 20 rows: every point is shown.",)


def test_enough_rows_keep_the_box(titanic: pd.DataFrame) -> None:
    assert recommend(titanic, "Sex", "Age", "compare")[0].kind == "box"


def test_small_n_beats_skewed_log() -> None:
    # 20 very skewed values: the strip (every point) wins over the box
    df = pd.DataFrame({"g": ["a", "b"] * 10, "v": np.geomspace(1, 1e6, 20)})
    specs = recommend(df, "g", "v", "compare")
    assert kinds(specs)[:2] == ["strip", "box"]


# ---------------------------------------------------------------------------
# imbalanced
# ---------------------------------------------------------------------------


def unbalanced() -> pd.DataFrame:
    values = np.linspace(0.5, 99.5, 100)
    return pd.DataFrame({"g": ["big"] * 97 + ["tiny"] * 3, "v": values})


def test_small_group_gives_a_caution_and_counts() -> None:
    specs = recommend(unbalanced(), "g", "v", "compare")
    box = specs[0]
    assert box.cautions == (
        "group 'tiny' of g holds only 3.0% of the rows (3): its shape is fragile",
    )
    assert box.get("counts") == [("x",)]
    figure = render(box, unbalanced())
    assert list(figure.layout.xaxis.categoryarray) == ["big (n=97)", "tiny (n=3)"]


def test_balanced_groups_have_no_caution(titanic: pd.DataFrame) -> None:
    specs = recommend(titanic, "Sex", "Age", "compare")
    assert not specs[0].cautions
    assert not specs[0].get("counts")


def test_density_gets_the_caution_but_no_counts() -> None:
    specs = recommend(unbalanced(), "g", "v", "distribution")
    assert specs[0].cautions
    assert not specs[0].get("counts")


# ---------------------------------------------------------------------------
# missing_note (EF-34)
# ---------------------------------------------------------------------------


def test_rows_without_age_are_counted(titanic: pd.DataFrame) -> None:
    specs = recommend(titanic, "Pclass", "Age", "compare")
    assert "177 rows without Age left out." in specs[0].notes


def test_missing_values_in_both_columns(titanic: pd.DataFrame) -> None:
    specs = recommend(titanic, "Embarked", "Age", "compare")
    assert (
        "179 rows with a missing value left out (2 without Embarked, 177 without Age)."
        in specs[0].notes
    )


def test_no_note_without_missing_values(titanic: pd.DataFrame) -> None:
    specs = recommend(titanic, "Pclass", "Fare", "compare")
    assert not any("left out" in note for note in specs[0].notes)


def test_missing_note_on_one_variable(titanic: pd.DataFrame) -> None:
    chart = cr.suggest(titanic, "Age", intent="distribution").best
    assert chart.notes == ("177 rows without Age left out.",)


# ---------------------------------------------------------------------------
# The whole pipeline
# ---------------------------------------------------------------------------


def test_guards_on_an_empty_list() -> None:
    ctx = context(pd.DataFrame({"a": [1, 2]}), {"a": "numeric"})
    assert apply_guards([], ctx) == []


def test_notes_are_shown_under_the_chart(titanic: pd.DataFrame) -> None:
    html = cr.suggest(titanic, "Pclass", "Age", "compare")._repr_html_()
    assert "177 rows without Age left out." in html


def test_every_guarded_chart_still_draws(titanic: pd.DataFrame) -> None:
    for x, y in [("Cabin", "Fare"), ("Embarked", "Age"), ("Age", "Fare")]:
        for chart in cr.suggest(titanic, x, y):
            assert isinstance(chart.figure, go.Figure)


def test_guards_do_not_modify_the_data(titanic: pd.DataFrame) -> None:
    before = titanic.copy()
    for chart in cr.suggest(titanic, "Cabin", "Fare", "compare"):
        chart.figure  # noqa: B018 - draw every figure
    pd.testing.assert_frame_equal(titanic, before)
