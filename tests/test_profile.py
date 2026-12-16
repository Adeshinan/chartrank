"""Tests for profile(): semantic type and indicators of each column (EF-01 to EF-06)."""

import time

import numpy as np
import pandas as pd
import pytest
from conftest import DATA_DIR

import chartrank as cr


@pytest.fixture
def passengers() -> pd.DataFrame:
    """A tiny Titanic-like DataFrame: 4 passengers, a few missing values."""
    return pd.DataFrame(
        {
            "Pclass": [1, 3, 3, 2],
            "Sex": ["female", "male", "male", None],
            "Age": [38.0, np.nan, 26.0, np.nan],
        }
    )


# ---------------------------------------------------------------------------
# The Profile object
# ---------------------------------------------------------------------------


def test_returns_a_profile_with_one_entry_per_column(passengers: pd.DataFrame) -> None:
    p = cr.profile(passengers)
    assert isinstance(p, cr.Profile)
    assert len(p) == 3
    assert [column.name for column in p] == ["Pclass", "Sex", "Age"]
    assert isinstance(p["Sex"], cr.ColumnProfile)


def test_to_frame_has_one_row_per_column(passengers: pd.DataFrame) -> None:
    frame = cr.profile(passengers).to_frame()
    assert list(frame.index) == ["Pclass", "Sex", "Age"]
    assert list(frame.columns) == list(cr.Profile.FIELDS)


def test_displays_as_a_table(passengers: pd.DataFrame) -> None:
    p = cr.profile(passengers)
    assert "<table" in p._repr_html_()
    assert repr(p).startswith("Profile of 3 columns")


def test_unknown_column_suggests_a_close_name(passengers: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="Did you mean 'Pclass'"):
        cr.profile(passengers)["Pclas"]


# ---------------------------------------------------------------------------
# Indicators (EF-03)
# ---------------------------------------------------------------------------


def test_dtype_is_the_original_one(passengers: pd.DataFrame) -> None:
    p = cr.profile(passengers)
    assert p["Pclass"].dtype == "int64"
    assert p["Age"].dtype == "float64"


def test_missing_is_a_share_between_0_and_1(passengers: pd.DataFrame) -> None:
    p = cr.profile(passengers)
    assert p["Pclass"].missing == 0.0
    assert p["Sex"].missing == 0.25  # 1 missing out of 4
    assert p["Age"].missing == 0.5  # 2 missing out of 4


def test_distinct_ignores_missing_values(passengers: pd.DataFrame) -> None:
    p = cr.profile(passengers)
    assert p["Pclass"].distinct == 3
    assert p["Sex"].distinct == 2  # female, male (None not counted)


def test_empty_dataframe_has_no_missing_values() -> None:
    p = cr.profile(pd.DataFrame({"Fare": pd.Series([], dtype="float64")}))
    assert p["Fare"].missing == 0.0
    assert p["Fare"].distinct == 0
    assert p["Fare"].type == "empty"


def test_skew_and_outliers_only_for_numbers(passengers: pd.DataFrame) -> None:
    p = cr.profile(passengers)
    assert not np.isnan(p["Pclass"].skew)
    assert np.isnan(p["Sex"].skew)
    assert np.isnan(p["Sex"].outliers)


def test_outliers_follow_the_iqr_rule() -> None:
    # Q1 = 2, Q3 = 4, IQR = 2: the fences are -1 and 7, so only 100 is extreme
    values = pd.DataFrame({"x": [1.0, 2, 2, 3, 3, 3, 4, 4, 5, 100]})
    assert cr.profile(values)["x"].outliers == pytest.approx(0.1)


def test_top_value_and_its_share(passengers: pd.DataFrame) -> None:
    p = cr.profile(passengers)
    assert p["Sex"].top == "male"
    assert p["Sex"].top_share == pytest.approx(2 / 3)  # 2 of 3 known values
    decimals = cr.profile(pd.DataFrame({"x": [1.5, 2.25, 3.75, 4.5]}))
    assert decimals["x"].top is None  # continuous: no "top" value


# ---------------------------------------------------------------------------
# Text that holds numbers, dates or yes/no answers
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("1 200,50", 1200.5),  # French: space for thousands, comma for decimals
        ("1 200,50", 1200.5),  # non-breaking space, as Excel writes it
        ("1.200,50", 1200.5),  # German style
        ("1,200.50", 1200.5),  # English style
        ("12,5", 12.5),
        ("1,200,000", 1200000.0),
        ("-3,75", -3.75),
    ],
)
def test_numbers_stored_as_text(text: str, number: float) -> None:
    # decimal companions, so that the column is continuous whatever the text
    df = pd.DataFrame({"price": [text, "10,5", "20,5"]})
    p = cr.profile(df)
    assert p["price"].type == "continuous"
    assert p["price"].note == "numbers stored as text"
    assert p.data["price"].iloc[0] == pytest.approx(number)


def test_european_dates_stored_as_text() -> None:
    df = pd.DataFrame({"day": ["14/12/2026", "15/12/2026", "02/01/2027", None]})
    p = cr.profile(df)
    assert p["day"].type == "date"
    assert p["day"].note == "dates stored as text"
    assert p.data["day"].iloc[2] == pd.Timestamp("2027-01-02")  # day first


def test_iso_dates_stored_as_text() -> None:
    p = cr.profile(pd.DataFrame({"day": ["2026-12-14", "2026-12-15", "2026-12-16"]}))
    assert p["day"].type == "date"


@pytest.mark.parametrize("words", [["Oui", "Non"], ["yes", "no"], ["TRUE", "False"]])
def test_yes_no_stored_as_text(words: list[str]) -> None:
    df = pd.DataFrame({"member": [words[0], words[1], words[0], None]})
    p = cr.profile(df)
    assert p["member"].type == "boolean"
    assert p["member"].note == "yes/no stored as text"


def test_text_is_converted_only_when_95_percent_can_be_read() -> None:
    # 18 numbers and 2 words: 90 % readable, below the 95 % threshold
    df = pd.DataFrame({"code": [str(i) for i in range(18)] + ["n/a", "unknown"]})
    assert cr.profile(df)["code"].note == ""
    lenient = cr.profile(df, thresholds={"parse_min_share": 0.9})
    assert lenient["code"].note == "numbers stored as text"


def test_labels_are_not_mistaken_for_booleans() -> None:
    df = pd.DataFrame({"answer": ["yes", "no", "maybe", "yes"]})
    assert cr.profile(df)["answer"].type == "category"


def test_the_original_data_is_never_converted() -> None:
    df = pd.DataFrame({"price": ["1 200,50", "980,00", "15,90"]})
    before = df.copy()
    cr.profile(df)
    pd.testing.assert_frame_equal(df, before)


# ---------------------------------------------------------------------------
# types= and thresholds= (EF-04, EF-05)
# ---------------------------------------------------------------------------


def test_types_forces_a_type(titanic: pd.DataFrame) -> None:
    p = cr.profile(titanic, types={"Pclass": "ordinal"})
    assert p["Pclass"].type == "ordinal"
    assert p["Pclass"].note == "type forced"
    assert p["Sex"].type == "category"  # the other columns are still detected


def test_types_with_unknown_column_suggests_a_close_name(titanic: pd.DataFrame) -> None:
    with pytest.raises(
        ValueError, match="Unknown column 'Pclas'. Did you mean 'Pclass'"
    ):
        cr.profile(titanic, types={"Pclas": "ordinal"})


def test_types_with_unknown_type_lists_the_valid_ones(titanic: pd.DataFrame) -> None:
    with pytest.raises(
        ValueError, match="Unknown type 'ordinl'.*'ordinal'.*continuous"
    ):
        cr.profile(titanic, types={"Pclass": "ordinl"})


def test_thresholds_change_the_detection(titanic: pd.DataFrame) -> None:
    # Cabin has 147 values: a category if up to 200 categories are allowed
    p = cr.profile(titanic, thresholds={"category_max_distinct": 200})
    assert p["Cabin"].type == "category"


def test_unknown_threshold_suggests_a_close_name(titanic: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="Did you mean 'category_max_distinct'"):
        cr.profile(titanic, thresholds={"category_max_distinc": 30})


# ---------------------------------------------------------------------------
# Files (EF-01)
# ---------------------------------------------------------------------------


def test_profile_reads_a_csv_path() -> None:
    p = cr.profile(DATA_DIR / "titanic.csv")
    assert p["Fare"].type == "continuous"


def test_rejects_non_dataframe_with_clear_message() -> None:
    with pytest.raises(TypeError, match="expects a pandas DataFrame"):
        cr.profile([1, 2, 3])  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Reference datasets: the "done when" of task 2.1
# ---------------------------------------------------------------------------

EXPECTED_TYPES = {
    "titanic.csv": {
        "PassengerId": "id",
        "Survived": "boolean",
        "Pclass": "discrete",
        "Name": "text",
        "Sex": "category",
        "Age": "continuous",
        "SibSp": "discrete",
        "Parch": "discrete",
        "Ticket": "high_cardinality",
        "Fare": "continuous",
        "Cabin": "high_cardinality",
        "Embarked": "category",
    },
    "penguins.csv": {
        "species": "category",
        "island": "category",
        "bill_length_mm": "continuous",
        "bill_depth_mm": "continuous",
        "flipper_length_mm": "continuous",
        "body_mass_g": "continuous",
        "sex": "category",
        "year": "discrete",
    },
    "tips.csv": {
        "total_bill": "continuous",
        "tip": "continuous",
        "sex": "category",
        "smoker": "boolean",  # "Yes" / "No" stored as text
        "day": "category",
        "time": "category",
        "size": "discrete",
    },
    "sales.csv": {
        "day": "date",  # "2026-01-05" stored as text
        "orders": "continuous",
        "revenue": "continuous",
        "channel": "category",
    },
}


@pytest.mark.parametrize("name", sorted(EXPECTED_TYPES))
def test_every_reference_dataset_is_typed_right(name: str) -> None:
    p = cr.profile(DATA_DIR / name)
    assert {column.name: column.type for column in p} == EXPECTED_TYPES[name]


def test_titanic_indicators(titanic: pd.DataFrame) -> None:
    p = cr.profile(titanic)
    assert p["Age"].missing == pytest.approx(0.199, abs=0.001)
    assert p["Cabin"].missing == pytest.approx(0.771, abs=0.001)
    assert p["Fare"].skew == pytest.approx(4.79, abs=0.01)
    assert p["Fare"].outliers == pytest.approx(0.130, abs=0.001)  # above ~65 £
    assert p["Sex"].top == "male"
    assert p["Sex"].top_share == pytest.approx(0.648, abs=0.001)


def test_titanic_is_not_modified(titanic: pd.DataFrame) -> None:
    before = titanic.copy()
    cr.profile(titanic)
    pd.testing.assert_frame_equal(titanic, before)


# ---------------------------------------------------------------------------
# Speed (preparing ENF-04)
# ---------------------------------------------------------------------------


def test_100_000_rows_are_profiled_quickly() -> None:
    n = 100_000
    i = np.arange(n)
    big = pd.DataFrame(
        {
            "id": i,
            "amount": (i % 997) * 1.37,
            "count": i % 7,
            "group": np.array(["a", "b", "c", "d"])[i % 4],
            "flag": i % 2,
            "price_text": [f"{v},50" for v in i % 1000],
            "day": pd.date_range("2020-01-01", periods=n, freq="min"),
        }
    )
    timings = []
    for _ in range(2):  # best of 2: a busy machine should not fail the test
        start = time.perf_counter()
        p = cr.profile(big)
        timings.append(time.perf_counter() - start)
    elapsed = min(timings)
    assert p["price_text"].type == "continuous"
    # target: under 1 s on a laptop; CI machines are slower, hence 3 s here
    assert elapsed < 3.0, f"profile() took {elapsed:.2f} s on 100,000 rows"
