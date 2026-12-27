"""Task of the target and association measures (3.1, EF-61, EF-62)."""

import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from chartrank.target import (
    MEASURES,
    TASKS,
    Association,
    association,
    cramers_v,
    detect_task,
    eta,
    spearman,
)

sys.path.insert(0, str(Path(__file__).parent / "golden"))

import golden  # noqa: E402


@pytest.fixture(scope="module")
def titanic():
    return golden.load_data("titanic.csv")


# --- the three measures, against values computed by hand -------------------


def test_cramers_v_by_hand():
    # table [[20, 10], [10, 20]], n = 60: every expected count is 15, so
    # chi2 = 4 * 5² / 15 = 20/3 and phi² = 1/9. Bergsma removes 1/59 from
    # phi², and 1/59 from the smaller side minus one.
    x = pd.Series(["a"] * 30 + ["b"] * 30)
    y = pd.Series(["y"] * 20 + ["n"] * 10 + ["y"] * 10 + ["n"] * 20)
    expected = math.sqrt((1 / 9 - 1 / 59) / (1 - 1 / 59))
    assert cramers_v(x, y) == pytest.approx(expected)


def test_cramers_v_correction_keeps_many_categories_near_zero():
    rng = np.random.default_rng(1)
    many = pd.Series(rng.integers(0, 150, 900))  # like 147 cabins
    target = pd.Series(rng.integers(0, 2, 900))
    plain_v = math.sqrt(
        _chi2(pd.crosstab(many, target).to_numpy()) / 900
    )  # no correction
    assert plain_v > 0.3
    assert cramers_v(many, target) < 0.1


def _chi2(table):
    table = table.astype(float)
    expected = np.outer(table.sum(axis=1), table.sum(axis=0)) / table.sum()
    return ((table - expected) ** 2 / expected).sum()


def test_eta_by_hand():
    # means 2 and 5, overall 3.5: between = 3·1.5² + 3·1.5² = 13.5;
    # total = 2.5² + 1.5² + 0.5² + 0.5² + 1.5² + 2.5² = 17.5, so inside = 4.
    # By chance: (k - 1) · inside / (n - k) = 1 · 4 / 4 = 1.
    values = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
    groups = pd.Series(["a", "a", "a", "b", "b", "b"])
    assert eta(values, groups) == pytest.approx(math.sqrt((13.5 - 1) / 17.5))


def test_eta_correction_keeps_many_groups_near_zero():
    rng = np.random.default_rng(2)
    values = pd.Series(rng.normal(0, 1, 300))
    groups = pd.Series(rng.integers(0, 100, 300))  # 100 groups of about 3
    assert eta(values, groups) < 0.2


def test_eta_is_zero_when_groups_have_the_same_mean():
    values = pd.Series([1.0, 3.0, 1.0, 3.0])
    assert eta(values, pd.Series(["a", "a", "b", "b"])) == 0


def test_spearman_by_hand():
    # ranks of y: 1, 2, 3.5, 5, 3.5 -> Pearson of the ranks = 8 / sqrt(10 · 9.5)
    x = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
    y = pd.Series([5.0, 6.0, 7.0, 8.0, 7.0])
    assert spearman(x, y) == pytest.approx(8 / math.sqrt(95))


def test_spearman_keeps_only_the_strength():
    x = pd.Series([1.0, 2.0, 3.0, 4.0])
    assert spearman(x, -(x**3)) == pytest.approx(1)


@pytest.mark.parametrize(
    "function", [lambda: eta(pd.Series([2.0, 2.0]), pd.Series(["a", "b"]))]
)
def test_no_variation_gives_nan(function):
    assert math.isnan(function())


def test_constant_parts_give_nan():
    one = pd.Series(["a", "a", "a"])
    assert math.isnan(cramers_v(one, pd.Series(["y", "n", "y"])))
    assert math.isnan(spearman(pd.Series([1.0, 1.0]), pd.Series([1.0, 2.0])))
    assert math.isnan(eta(pd.Series([1.0, 2.0]), pd.Series(["a", "a"])))
    assert math.isnan(eta(pd.Series([1.0, 2.0]), pd.Series(["a", "b"])))


# --- task of the target -----------------------------------------------------


@pytest.mark.parametrize(
    ("data", "target", "task"),
    [
        ("titanic.csv", "Survived", "binary"),
        ("titanic.csv", "Sex", "binary"),
        ("titanic.csv", "Pclass", "multiclass"),
        ("titanic.csv", "Embarked", "multiclass"),
        ("titanic.csv", "Fare", "regression"),
        ("penguins.csv", "species", "multiclass"),
        ("tips.csv", "total_bill", "regression"),
        ("tips.csv", "smoker", "binary"),
    ],
)
def test_task_is_detected(data, target, task):
    assert detect_task(golden.load_data(data), target) == task


def test_whole_numbers_are_classes_up_to_20_values():
    df = pd.DataFrame({"few": np.arange(300) % 15, "many": np.arange(300) % 40})
    assert detect_task(df, "few") == "multiclass"
    assert detect_task(df, "many") == "regression"


def test_task_can_be_forced(titanic):
    assert detect_task(titanic, "Survived", task="multiclass") == "multiclass"
    assert detect_task(titanic, "Pclass", task="regression") == "regression"


@pytest.mark.parametrize(
    ("target", "task", "message"),
    [
        ("Pclass", "binary", "2 values; 'Pclass' has 3"),
        ("Sex", "regression", "numeric target"),
        ("Fare", "multiclass", "continuous numbers"),
        ("Survived", "binari", "Did you mean 'binary'"),
    ],
)
def test_a_forced_task_must_fit_the_values(titanic, target, task, message):
    with pytest.raises(ValueError, match=message):
        detect_task(titanic, target, task=task)


@pytest.mark.parametrize(
    ("target", "what"), [("Name", "free text"), ("PassengerId", "identifier")]
)
def test_some_columns_cannot_be_a_target(titanic, target, what):
    with pytest.raises(ValueError, match=f"is (an? )?{what}"):
        detect_task(titanic, target)


def test_unknown_target_suggests_a_name(titanic):
    with pytest.raises(ValueError, match="Did you mean 'Survived'"):
        detect_task(titanic, "Survive")


def test_tasks_match_fitrank():
    assert TASKS == ("binary", "multiclass", "regression")


# --- association ------------------------------------------------------------


def test_titanic_sex_and_class_come_before_age(titanic):
    sex = association(titanic, "Sex", "Survived")
    pclass = association(titanic, "Pclass", "Survived")
    age = association(titanic, "Age", "Survived")
    assert sex == Association("cramers_v", pytest.approx(0.54, abs=0.005), 891)
    assert pclass.measure == "cramers_v"
    assert age.measure == "eta"
    assert sex.value > pclass.value > 2 * age.value


def test_missing_values_are_left_out(titanic):
    assert association(titanic, "Age", "Survived").n == 714
    assert association(titanic, "Embarked", "Fare").n == 889


@pytest.mark.parametrize(
    ("x", "target", "measure"),
    [
        ("Sex", "Survived", "cramers_v"),
        ("Fare", "Survived", "eta"),
        ("Pclass", "Fare", "eta"),
        ("Age", "Fare", "spearman"),
    ],
)
def test_the_measure_suits_the_types(titanic, x, target, measure):
    result = association(titanic, x, target)
    assert result.measure == measure
    assert measure in MEASURES
    assert 0 <= result.value <= 1


def test_measure_matches_the_functions(titanic):
    rows = titanic[["Age", "Fare"]].dropna()
    expected = spearman(rows["Age"], rows["Fare"])
    assert association(titanic, "Age", "Fare").value == pytest.approx(expected)


@pytest.fixture(scope="module")
def synthetic():
    rng = np.random.default_rng(42)
    n = 2000
    number = rng.normal(50, 10, n)
    classes = rng.choice(["a", "b", "c"], n)
    return pd.DataFrame(
        {
            "binary_target": rng.choice(["yes", "no"], n),
            "class_target": classes,
            "number_target": number,
            "noise_number": rng.normal(0, 1, n),
            "noise_group": rng.choice(["u", "v", "w", "z"], n),
            "copy_binary": None,
            "copy_class": classes,
            "copy_number": number * 3 + 1,
        }
    ).assign(copy_binary=lambda d: d["binary_target"])


@pytest.mark.parametrize("target", ["binary_target", "class_target", "number_target"])
@pytest.mark.parametrize("x", ["noise_number", "noise_group"])
def test_a_random_column_is_close_to_zero(synthetic, x, target):
    assert association(synthetic, x, target).value < 0.05


@pytest.mark.parametrize(
    ("x", "target"),
    [
        ("copy_binary", "binary_target"),
        ("copy_class", "class_target"),
        ("copy_number", "number_target"),
    ],
)
def test_a_copy_of_the_target_gives_one(synthetic, x, target):
    assert association(synthetic, x, target).value == pytest.approx(1)


def test_a_date_is_measured_as_a_number():
    sales = golden.load_data("sales.csv")
    result = association(sales, "day", "revenue")
    assert result.measure == "spearman"
    assert result.value > 0.3


def test_nan_when_complete_rows_do_not_vary():
    df = pd.DataFrame({"x": [1.5, 2.5, np.nan, np.nan], "y": ["a", "a", "b", "b"]})
    assert math.isnan(association(df, "x", "y").value)


@pytest.mark.parametrize(
    ("x", "message"),
    [("Survived", "both 'Survived'"), ("Name", "cannot be measured"), ("Sx", "'Sex'")],
)
def test_clear_errors(titanic, x, message):
    with pytest.raises(ValueError, match=message):
        association(titanic, x, "Survived")


def test_the_dictionary_is_used(titanic):
    as_number = {"columns": {"Pclass": {"type": "continuous"}}}
    assert (
        association(titanic, "Pclass", "Survived", dictionary=as_number).measure
        == "eta"
    )


def test_data_is_never_modified(titanic):
    before = titanic.copy()
    association(titanic, "Fare", "Survived")
    detect_task(titanic, "Survived")
    assert_frame_equal(titanic, before)


def test_positive_class_is_the_larger_value():
    from chartrank.target import positive_class

    assert positive_class(pd.Series([0, 1, 0])) == 1
    assert positive_class(pd.Series([True, False])) is True
    assert positive_class(pd.Series(["no", "yes", None])) == "yes"
    assert positive_class(pd.Series([1, "b"], dtype=object)) == "b"  # as text
    assert positive_class(pd.Series([np.nan, np.nan])) is None
