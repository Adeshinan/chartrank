"""Tests of the data dictionary (task 2.2, EF-10 to EF-12)."""

from pathlib import Path

import pandas as pd
import pytest

import chartrank as cr
from chartrank.dictionary import ColumnInfo, Dictionary, load_dictionary
from chartrank.recommend import recommend

EXAMPLE = Path(__file__).parent.parent / "examples" / "titanic_dict.yaml"

TITANIC_DICT = {
    "columns": {
        "Fare": {"description": "Ticket price", "unit": "£"},
        "Pclass": {
            "type": "ordinal",
            "order": [1, 2, 3],
            "labels": {1: "1st", 2: "2nd", 3: "3rd"},
        },
        "PassengerId": {"role": "id"},
        "Name": {"role": "ignore"},
    }
}


# --- Reading and checking a dictionary --------------------------------------


def test_reads_a_dict() -> None:
    d = load_dictionary(TITANIC_DICT)
    assert len(d) == 4
    assert d["Pclass"].order == (1, 2, 3)
    assert d["Pclass"].labels[1] == "1st"
    assert d["Fare"].title("Fare") == "Ticket price (£)"
    assert d["Name"].role == "ignore"


def test_reads_a_yaml_file(tmp_path: Path) -> None:
    path = tmp_path / "dict.yaml"
    path.write_text(
        "columns:\n"
        "  Fare: {description: Ticket price, unit: £}\n"
        "  Pclass: {order: [1, 2, 3], labels: {1: 1st}}\n",
        encoding="utf-8",
    )
    d = load_dictionary(path)
    assert d["Fare"].unit == "£"
    assert d["Pclass"].labels == {1: "1st"}  # YAML keys keep their type (int)
    assert load_dictionary(str(path))["Fare"].unit == "£"


def test_example_dictionary_loads(titanic: pd.DataFrame) -> None:
    """Done when: the Titanic dictionary is in examples/ and loads without error."""
    p = cr.profile(titanic, dictionary=EXAMPLE)
    assert p["Pclass"].type == "ordinal"
    assert p["PassengerId"].type == "id"
    assert p.dictionary["Embarked"].labels["S"] == "Southampton"


@pytest.mark.parametrize("empty", [None, {}, {"columns": {}}, {"columns": None}])
def test_empty_dictionary(empty: object) -> None:
    assert len(load_dictionary(empty)) == 0  # type: ignore[arg-type]


def test_a_column_without_settings_is_allowed() -> None:
    assert load_dictionary({"columns": {"Fare": None}})["Fare"] == ColumnInfo()


def test_unknown_column_gives_empty_info() -> None:
    d = load_dictionary(TITANIC_DICT)
    assert "Age" not in d
    assert d["Age"] == ColumnInfo()
    assert d["Age"].title("Age") == "Age"


def test_existing_dictionary_is_reused() -> None:
    d = load_dictionary(TITANIC_DICT)
    assert load_dictionary(d) is d
    assert "4 columns" in repr(d)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ({"Fare": {"unit": "£"}}, "'columns' section"),
        ({"columns": ["Fare"]}, "map each column"),
        ({"columns": {"Fare": "£"}}, "must be a set of keys"),
        ({"columns": {"Fare": {"unti": "£"}}}, "Did you mean 'unit'"),
        ({"columns": {"Pclass": {"type": "ordinl"}}}, "Did you mean 'ordinal'"),
        ({"columns": {"Pclass": {"type": "empty"}}}, "Unknown type 'empty'"),
        ({"columns": {"Name": {"role": "ignored"}}}, "Did you mean 'ignore'"),
        ({"columns": {"Pclass": {"order": "1, 2, 3"}}}, "must be a list"),
        ({"columns": {"Pclass": {"order": [1, 2, 2]}}}, "a value twice"),
        ({"columns": {"Pclass": {"labels": ["1st"]}}}, "map each value"),
    ],
)
def test_invalid_dictionary(content: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        load_dictionary(content)


def test_error_names_the_column() -> None:
    with pytest.raises(ValueError, match="Column 'Fare' in the data dictionary"):
        load_dictionary({"columns": {"Fare": {"unti": "£"}}})


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="Data dictionary not found"):
        load_dictionary(tmp_path / "nope.yaml")


def test_invalid_yaml(tmp_path: Path) -> None:
    path = tmp_path / "bad.yaml"
    path.write_text("columns: {Fare: [unclosed\n", encoding="utf-8")
    with pytest.raises(ValueError, match="not valid YAML"):
        load_dictionary(path)


def test_wrong_source_type() -> None:
    with pytest.raises(TypeError, match="YAML file or a dict"):
        load_dictionary(42)  # type: ignore[arg-type]


# --- The dictionary in profile() -----------------------------------------------


def test_pclass_becomes_ordinal(titanic: pd.DataFrame) -> None:
    assert cr.profile(titanic)["Pclass"].type == "discrete"
    p = cr.profile(titanic, dictionary=TITANIC_DICT)
    assert p["Pclass"].type == "ordinal"
    assert p["Pclass"].note == "type from dictionary"
    assert p.dictionary["Pclass"].order == (1, 2, 3)


def test_order_alone_means_ordinal(titanic: pd.DataFrame) -> None:
    p = cr.profile(titanic, dictionary={"columns": {"Pclass": {"order": [3, 2, 1]}}})
    assert p["Pclass"].type == "ordinal"


def test_role_id_and_ignore(titanic: pd.DataFrame) -> None:
    p = cr.profile(titanic, dictionary=TITANIC_DICT)
    assert p["PassengerId"].type == "id"
    assert "ignored (dictionary)" in p["Name"].note


def test_types_wins_over_dictionary(titanic: pd.DataFrame) -> None:
    """Priority: types= > dictionary > detection."""
    p = cr.profile(titanic, dictionary=TITANIC_DICT, types={"Pclass": "category"})
    assert p["Pclass"].type == "category"
    assert p["Pclass"].note == "type forced"


def test_empty_dictionary_changes_nothing(titanic: pd.DataFrame) -> None:
    before = cr.profile(titanic).to_frame()
    after = cr.profile(titanic, dictionary={"columns": {}}).to_frame()
    pd.testing.assert_frame_equal(before, after)


def test_unknown_column_in_dictionary(titanic: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="Did you mean 'Cabin'"):
        cr.profile(titanic, dictionary={"columns": {"Cabn": {"unit": "-"}}})


def test_order_must_hold_every_value(titanic: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="misses 1 value.*3"):
        cr.profile(titanic, dictionary={"columns": {"Pclass": {"order": [1, 2]}}})


def test_order_written_as_text_is_reported(titanic: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="not written as text"):
        cr.profile(
            titanic, dictionary={"columns": {"Pclass": {"order": ["1", "2", "3"]}}}
        )


def test_profile_keeps_only_dictionary_of_present_columns() -> None:
    df = pd.DataFrame({"a": [1, 2, 3]})
    p = cr.profile(df, dictionary={"columns": {"a": {"unit": "kg"}}})
    assert list(p.dictionary) == ["a"]
    assert isinstance(cr.profile(df).dictionary, Dictionary)


def test_data_is_not_modified(titanic: pd.DataFrame) -> None:
    copy = titanic.copy()
    cr.profile(titanic, dictionary=TITANIC_DICT)
    pd.testing.assert_frame_equal(titanic, copy)


# --- The dictionary in suggest() and recommend() ------------------------------------


def test_suggest_accepts_a_dictionary(titanic: pd.DataFrame) -> None:
    g = cr.suggest(titanic, "Pclass", "Fare", "compare", dictionary=EXAMPLE)
    assert g.best.spec.kind == "box"
    assert g.best.figure.data  # draws without error


def test_dictionary_typo_is_reported_by_suggest(titanic: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="Did you mean 'Cabin'"):
        cr.suggest(
            titanic, "Pclass", "Fare", "compare", dictionary={"columns": {"Cabn": {}}}
        )


def test_ignored_column_cannot_be_drawn(titanic: pd.DataFrame) -> None:
    dictionary = {"columns": {"Fare": {"role": "ignore"}}}
    with pytest.raises(ValueError, match="role: ignore"):
        recommend(titanic, "Pclass", "Fare", "compare", dictionary=dictionary)


def test_dictionary_type_makes_a_column_drawable() -> None:
    # 25 distinct integers: an "id" for the detection, a number for the user
    df = pd.DataFrame({"score": range(25), "group": ["a", "b"] * 12 + ["a"]})
    with pytest.raises(ValueError, match="identifier"):
        recommend(df, "group", "score", "compare")
    dictionary = {"columns": {"score": {"type": "continuous"}}}
    specs = recommend(df, "group", "score", "compare", dictionary=dictionary)
    assert "box" in [spec.kind for spec in specs]
