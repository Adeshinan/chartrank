"""rank(df, target=): ranking, warnings and data leaks (3.2)."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

import chartrank as cr
from chartrank.rank import LEAK_THRESHOLD, SCORE_COLUMNS
from chartrank.target import association

sys.path.insert(0, str(Path(__file__).parent / "golden"))

import golden  # noqa: E402


@pytest.fixture(scope="module")
def titanic():
    return golden.load_data("titanic.csv")


@pytest.fixture(scope="module")
def ranking(titanic):
    return cr.rank(titanic, target="Survived")


def test_titanic_sex_and_class_come_first(ranking):
    assert ranking.task == "binary"
    assert ranking.target == "Survived"
    assert list(ranking.scores["variable"][:2]) == ["Sex", "Pclass"]
    assert ranking.scores["strength"][0] == pytest.approx(0.54, abs=0.005)


def test_scores_are_a_sorted_table(ranking):
    scores = ranking.scores
    assert tuple(scores.columns) == SCORE_COLUMNS
    assert scores["strength"].is_monotonic_decreasing
    assert scores["strength"].between(0, 1).all()
    assert list(scores.index) == list(range(len(scores)))
    assert len(ranking) == len(scores) == 9


def test_scores_match_association(titanic, ranking):
    fare = ranking.scores.set_index("variable").loc["Fare"]
    expected = association(titanic, "Fare", "Survived")
    assert (fare["measure"], fare["strength"], fare["n"]) == (
        expected.measure,
        pytest.approx(expected.value),
        expected.n,
    )


def test_identifiers_and_free_text_are_excluded_and_listed(ranking):
    assert ranking.warnings == [
        "'PassengerId' excluded: identifier.",
        "'Name' excluded: free text.",
    ]
    assert not {"PassengerId", "Name", "Survived"} & set(ranking.scores["variable"])


def test_a_copy_of_the_target_comes_first_and_is_flagged(titanic):
    leaky = titanic.assign(leak=titanic["Survived"] * 1)
    r = cr.rank(leaky, target="Survived")
    assert r.scores["variable"][0] == "leak"
    assert r.warnings[0] == (
        "'leak' is almost perfectly associated with the target (1.00): "
        "check that it is not computed from the target."
    )


def test_ticket_is_flagged_as_a_leak_for_fare(titanic):
    r = cr.rank(titanic, target="Fare")
    assert r.task == "regression"
    assert r.scores["variable"][0] == "Ticket"
    assert any(w.startswith("'Ticket' is almost perfectly") for w in r.warnings)


def test_no_leak_below_the_threshold(ranking):
    assert ranking.scores["strength"].max() < LEAK_THRESHOLD
    assert not any("almost perfectly" in w for w in ranking.warnings)


def test_the_note_recalls_fitrank(ranking):
    assert "not the importance" in ranking.note
    assert "FitRank" in ranking.note


def test_top_keeps_the_strongest(titanic):
    r = cr.rank(titanic, target="Survived", top=3)
    assert list(r.scores["variable"]) == ["Sex", "Pclass", "Ticket"]


def test_top_must_be_positive(titanic):
    with pytest.raises(ValueError, match="top must be 1 or more"):
        cr.rank(titanic, target="Survived", top=0)


def test_task_can_be_forced(titanic):
    assert cr.rank(titanic, target="Pclass", task="regression").task == "regression"


def test_unknown_target_suggests_a_name(titanic):
    with pytest.raises(ValueError, match="Did you mean 'Survived'"):
        cr.rank(titanic, target="Survivd")


def test_a_text_target_is_refused(titanic):
    with pytest.raises(ValueError, match="cannot be a target"):
        cr.rank(titanic, target="Name")


def test_dictionary_roles(titanic):
    dictionary = {"columns": {"Ticket": {"role": "ignore"}, "Cabin": {"role": "id"}}}
    r = cr.rank(titanic, target="Survived", dictionary=dictionary)
    assert "'Ticket' excluded: marked 'role: ignore' in the data dictionary." in (
        r.warnings
    )
    assert "'Cabin' excluded: identifier." in r.warnings
    assert not {"Ticket", "Cabin"} & set(r.scores["variable"])


def test_an_ignored_target_is_refused(titanic):
    dictionary = {"columns": {"Survived": {"role": "ignore"}}}
    with pytest.raises(ValueError, match="role: ignore"):
        cr.rank(titanic, target="Survived", dictionary=dictionary)


def test_columns_that_cannot_be_measured():
    df = pd.DataFrame(
        {
            "y": ["a", "b"] * 20,
            "constant": [1.5] * 40,
            "empty": [np.nan] * 40,
            "only_with_a": [1.5, np.nan] * 20,  # known only where y is "a"
            "x": np.linspace(0.5, 9.5, 40),
        }
    )
    r = cr.rank(df, target="y")
    assert list(r.scores["variable"]) == ["x"]
    assert r.warnings == [
        "'constant' excluded: constant (a single value).",
        "'empty' excluded: empty.",
        "'only_with_a' excluded: constant (a single value).",
    ]


def test_no_variation_in_the_complete_rows():
    df = pd.DataFrame({"y": ["a", "b"] * 20, "x": [1.5, np.nan, 2.5, np.nan] * 10})
    r = cr.rank(df, target="y")
    assert r.scores.empty
    assert r.warnings == [
        "'x' excluded: fewer than 2 distinct values in the rows where it and "
        "the target are both known."
    ]
    assert "Ranking of 0 columns" in repr(r)


def test_warnings_and_note_in_french(titanic):
    r = cr.rank(titanic.assign(leak=titanic["Survived"]), "Survived", lang="fr")
    assert r.warnings[0].startswith("« leak » est associée presque parfaitement")
    assert "« Name » exclue : texte libre." in r.warnings
    assert "FitRank" in r.note


def test_ties_keep_the_order_of_the_data():
    df = pd.DataFrame(
        {"y": ["a", "b"] * 20, "b": ["u", "v"] * 20, "a": ["u", "v"] * 20}
    )
    assert list(cr.rank(df, "y").scores["variable"]) == ["b", "a"]


def test_display(ranking):
    text = repr(ranking)
    assert text.startswith("Ranking of 9 columns by association with 'Survived'")
    assert "! 'Name' excluded: free text." in text
    page = ranking._repr_html_()
    assert "<table" in page and "Sex" in page and "FitRank" in page


def test_accepts_a_file(tmp_path, titanic):
    path = tmp_path / "titanic.csv"
    titanic.to_csv(path, index=False)
    assert cr.rank(path, "Survived").scores["variable"][0] == "Sex"


def test_data_is_never_modified(titanic):
    before = titanic.copy()
    cr.rank(titanic, target="Survived")
    assert_frame_equal(titanic, before)
