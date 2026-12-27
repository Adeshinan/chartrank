"""Tests for recommend(): from two columns and an intent to ranked ChartSpecs."""

import pandas as pd
import pytest

from chartrank.recommend import recommend, recommend_with_profile
from chartrank.spec import ChartSpec


def kinds(specs: list[ChartSpec]) -> list[str]:
    return [spec.kind for spec in specs]


# ---------------------------------------------------------------------------
# Titanic: the "done when" of task 1.2
# ---------------------------------------------------------------------------


def test_titanic_fare_by_class(titanic: pd.DataFrame) -> None:
    specs = recommend(titanic, "Pclass", "Fare", "compare")
    assert kinds(specs) == ["box", "violin", "bar_median", "strip"]
    assert [spec.rank for spec in specs] == [1, 2, 3, 4]
    assert specs[0].is_best
    assert all(spec.x == "Pclass" and spec.y == "Fare" for spec in specs)
    assert all(spec.intent == "compare" for spec in specs)


def test_swapped_columns_are_put_back_in_order(titanic: pd.DataFrame) -> None:
    specs = recommend(titanic, "Fare", "Pclass", "compare")
    assert kinds(specs) == ["box", "violin", "bar_median", "strip"]
    assert specs[0].x == "Pclass"
    assert specs[0].y == "Fare"


def test_boolean_drawn_as_category(titanic: pd.DataFrame) -> None:
    assert recommend(titanic, "Survived", "Fare", "compare")[0].kind == "box"


def test_numeric_vs_boolean_has_its_own_row(titanic: pd.DataFrame) -> None:
    specs = recommend(titanic, "Fare", "Survived", "compare")
    assert kinds(specs) == ["rate_by_bin", "box_by_class", "histogram_by_class"]


def test_relationship_between_two_numbers(titanic: pd.DataFrame) -> None:
    assert recommend(titanic, "Age", "Fare", "relationship")[0].kind == "scatter"


def test_two_categories(titanic: pd.DataFrame) -> None:
    assert recommend(titanic, "Sex", "Embarked", "composition")[0].kind == "grouped_bar"


def test_date_and_number_trend() -> None:
    sales = pd.DataFrame(
        {
            "day": pd.date_range("2026-11-01", periods=30, freq="D"),
            "revenue": [100.0 + 3.5 * i for i in range(30)],
        }
    )
    assert kinds(recommend(sales, "day", "revenue", "trend")) == [
        "line_rolling",
        "line",
        "area",
    ]


def test_date_and_category_composition() -> None:
    orders = pd.DataFrame(
        {
            "day": pd.date_range("2026-11-01", periods=30, freq="D"),
            "channel": ["web", "shop", "phone"] * 10,
        }
    )
    assert recommend(orders, "day", "channel", "composition")[0].kind == (
        "stacked_area_100"
    )


def test_is_deterministic(titanic: pd.DataFrame) -> None:
    first = recommend(titanic, "Pclass", "Fare", "compare")
    second = recommend(titanic, "Pclass", "Fare", "compare")
    assert first == second


def test_input_dataframe_is_not_modified(titanic: pd.DataFrame) -> None:
    before = titanic.copy()
    recommend(titanic, "Pclass", "Fare", "compare")
    pd.testing.assert_frame_equal(titanic, before)


# ---------------------------------------------------------------------------
# Clear errors (EF-25, ENF-09): what is wrong and what to do
# ---------------------------------------------------------------------------


def test_impossible_intent_lists_the_possible_ones(titanic: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="trend") as error:
        recommend(titanic, "Pclass", "Fare", "trend")
    assert "distribution, compare" in str(error.value)


def test_unknown_intent_suggests_a_close_name(titanic: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="Did you mean 'compare'"):
        recommend(titanic, "Pclass", "Fare", "comapre")


def test_unknown_intent_without_close_name_lists_all(titanic: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="Possible values: distribution") as error:
        recommend(titanic, "Pclass", "Fare", "xyz")
    assert "Did you mean" not in str(error.value)


def test_unknown_column_suggests_a_close_name(titanic: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="Did you mean 'Fare'"):
        recommend(titanic, "Pclass", "Fair", "compare")


def test_identifier_column_is_refused(titanic: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="PassengerId.*identifier"):
        recommend(titanic, "PassengerId", "Fare", "compare")


def test_same_column_twice_is_refused(titanic: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="two different columns"):
        recommend(titanic, "Fare", "Fare", "relationship")


def test_no_intent_at_all(titanic: pd.DataFrame) -> None:
    dates = pd.DataFrame(
        {
            "start": pd.date_range("2026-01-01", periods=5),
            "end": pd.date_range("2026-02-01", periods=5),
        }
    )
    with pytest.raises(ValueError, match="No chart is available"):
        recommend(dates, "start", "end", "trend")


def test_rejects_non_dataframe() -> None:
    with pytest.raises(TypeError, match="expects a pandas DataFrame"):
        recommend([1, 2], "a", "b", "compare")  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# One variable (section 6.1, EF-21)
# ---------------------------------------------------------------------------


def test_one_number_distribution(titanic: pd.DataFrame) -> None:
    specs = recommend(titanic, "Fare", intent="distribution")
    assert kinds(specs) == [
        "histogram",
        "box_single",
        "violin_single",
        "density",
        "ecdf",
    ]
    assert all(spec.y is None for spec in specs)
    assert specs[0].is_best


def test_one_category_composition_offers_a_donut(titanic: pd.DataFrame) -> None:
    specs = recommend(titanic, "Embarked", intent="composition")
    assert kinds(specs) == ["bar_sorted", "bar_100", "donut"]


def test_no_donut_above_5_slices() -> None:
    df = pd.DataFrame({"fruit": list("abcdef") * 5})
    assert "donut" not in kinds(recommend(df, "fruit", intent="composition"))


def test_many_categories_alone_give_top_10_bars(titanic: pd.DataFrame) -> None:
    # Cabin: 147 values
    assert kinds(recommend(titanic, "Cabin", intent="distribution")) == [
        "bar_top",
        "treemap",
    ]


def test_ordinal_alone_keeps_its_order(titanic: pd.DataFrame) -> None:
    dictionary = {"columns": {"Pclass": {"order": [1, 2, 3]}}}
    specs = recommend(titanic, "Pclass", intent="distribution", dictionary=dictionary)
    assert kinds(specs) == ["bar_ordered", "bar_cumulative"]


def test_boolean_alone(titanic: pd.DataFrame) -> None:
    assert recommend(titanic, "Survived", intent="composition")[0].kind == "bar_100"


def test_date_alone() -> None:
    orders = pd.DataFrame({"day": pd.date_range("2026-11-01", periods=30, freq="D")})
    assert kinds(recommend(orders, "day", intent="trend")) == [
        "count_line",
        "count_bar_period",
    ]


def test_one_variable_impossible_intent(titanic: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="'Fare' \\(numeric\\)") as error:
        recommend(titanic, "Fare", intent="trend")
    assert "Possible intents for these columns: distribution" in str(error.value)


def test_one_identifier_is_refused(titanic: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="PassengerId.*identifier"):
        recommend(titanic, "PassengerId")


def test_one_text_column_is_refused(titanic: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="Name.*free text"):
        recommend(titanic, "Name")


# ---------------------------------------------------------------------------
# Without an intent: grouped by intent, at most 2 per intent (EF-24)
# ---------------------------------------------------------------------------


def test_sex_without_intent_gives_distribution_and_composition(
    titanic: pd.DataFrame,
) -> None:
    specs = recommend(titanic, "Sex")
    assert [(s.intent, s.kind) for s in specs] == [
        ("distribution", "bar_sorted"),
        ("distribution", "bar_100"),
        ("composition", "donut"),  # the bars are not shown twice
    ]
    assert [s.rank for s in specs] == [1, 2, 3]


def test_at_most_2_per_intent(titanic: pd.DataFrame) -> None:
    specs = recommend(titanic, "Pclass", "Fare")
    assert [(s.intent, s.kind) for s in specs] == [
        ("distribution", "density_by_group"),
        ("distribution", "histogram_overlay"),
        ("compare", "box"),
        ("compare", "violin"),
    ]


def test_without_intent_charts_keep_their_order(titanic: pd.DataFrame) -> None:
    # Fare (numeric) vs Pclass (category): the category goes back on x
    specs = recommend(titanic, "Fare", "Pclass")
    assert all(spec.x == "Pclass" for spec in specs)


def test_never_more_than_5_charts(titanic: pd.DataFrame) -> None:
    for x, y in [("Sex", "Embarked"), ("Age", "Fare"), ("Fare", None)]:
        assert 1 <= len(recommend(titanic, x, y)) <= 5


def test_without_intent_and_nothing_possible() -> None:
    dates = pd.DataFrame(
        {
            "start": pd.date_range("2026-01-01", periods=5),
            "end": pd.date_range("2026-02-01", periods=5),
        }
    )
    with pytest.raises(ValueError, match="No chart is available"):
        recommend(dates, "start", "end")


def test_first_kinds_come_before_the_catalog(titanic: pd.DataFrame) -> None:
    specs, _ = recommend_with_profile(
        titanic, "Sex", "Survived", "compare", first=("bar_rate",)
    )
    assert kinds(specs) == [
        "bar_rate",
        "grouped_bar",
        "stacked_bar_100",
        "count_heatmap",
    ]
    assert specs[0].is_best


def test_first_kinds_are_not_added_when_the_columns_are_swapped(
    titanic: pd.DataFrame,
) -> None:
    # Fare by Survived is drawn as Survived on x: bar_rate needs the category on x
    specs, _ = recommend_with_profile(
        titanic, "Fare", "Pclass", "compare", first=("bar_rate",)
    )
    assert "bar_rate" not in kinds(specs)


def test_suggest_never_proposes_the_rate_by_group(titanic: pd.DataFrame) -> None:
    # kept out of the catalog: the golden pairs (Pclass x Survived) are frozen
    assert "bar_rate" not in kinds(recommend(titanic, "Sex", "Survived", "compare"))
