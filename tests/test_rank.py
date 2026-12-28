"""rank(df, target=): ranking, warnings and data leaks (3.2)."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import pytest
from pandas.testing import assert_frame_equal

import chartrank as cr
from chartrank.rank import (
    INTEREST_COLUMNS,
    LEAK_THRESHOLD,
    SCORE_COLUMNS,
    combine,
)
from chartrank.rank import interest as interest_parts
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


# --- 3.3: the ★ chart of each column and its sentence -----------------------


@pytest.fixture(scope="module")
def penguins():
    return golden.load_data("penguins.csv")


FARE_IN_POUNDS = {"columns": {"Fare": {"unit": "£"}}}


def test_sex_sentence_gives_the_survival_rates(ranking):
    assert ranking["Sex"].why == (
        "Survived is 1 for 74.2% of the rows where Sex is female, against 18.9% "
        "where it is male (Cramér's V 0.54)."
    )


def test_sentences_in_french(titanic):
    r = cr.rank(titanic, "Survived", dictionary=FARE_IN_POUNDS, lang="fr")
    assert r["Sex"].why == (
        "Survived vaut 1 pour 74,2 % des lignes où Sex vaut female, contre 18,9 % "
        "où Sex vaut male (V de Cramér 0,54)."
    )
    assert "26 £" in r["Fare"].why and "10,50 £" in r["Fare"].why


def test_fare_sentence_compares_the_medians(titanic):
    r = cr.rank(titanic, "Survived", dictionary=FARE_IN_POUNDS)
    assert r["Fare"].why == (
        "The median of Fare is £26 when Survived is 1, against £10.50 when it "
        "is 0 (η 0.26)."
    )


def test_same_object_every_time(ranking):
    assert ranking[0] is ranking["Sex"]
    assert ranking["Sex"] is ranking["Sex"]
    assert ranking[-1] is ranking[len(ranking) - 1]
    assert [chart.column for chart in ranking] == list(ranking.scores["variable"])


def test_a_ranked_chart_is_a_chart_of_suggest(titanic, ranking):
    fare = ranking["Fare"]
    assert isinstance(fare, cr.Chart)
    assert fare.spec == cr.suggest(titanic, "Fare", "Survived", "compare").best.spec
    assert isinstance(fare.figure, go.Figure)
    assert fare.spec.is_best and fare.title.startswith("★")
    assert (fare.column, fare.target, fare.task) == ("Fare", "Survived", "binary")
    assert fare.association == association(titanic, "Fare", "Survived")


def test_category_against_binary_target_shows_the_rates_with_sizes(ranking):
    sex = ranking["Sex"]
    assert sex.spec.kind == "bar_rate"
    bars = sex.figure.data[0]
    assert list(bars.x) == ["male", "female"]  # natural_order: most frequent first
    assert list(bars.y) == pytest.approx([18.9, 74.2], abs=0.05)
    assert list(bars.text) == ["n=577", "n=314"]
    assert list(sex.figure.layout.yaxis.range) == [0, 100]  # bars from zero


def test_guard_rules_apply(ranking):
    assert ranking["Ticket"].notes[0].startswith("Top 10 of the 681 values")
    assert "687 rows without Cabin left out." in ranking["Cabin"].notes


def test_no_sentence_claims_a_cause(titanic):
    for lang in ("en", "fr"):
        for target in ("Survived", "Fare"):
            for chart in cr.rank(titanic, target, lang=lang):
                assert "caus" not in chart.why.lower()
                assert "because" not in chart.why.lower()


def test_numeric_target(titanic):
    r = cr.rank(titanic, target="Fare")
    assert r["Pclass"].spec.kind == "box"  # no "relationship" chart: compare
    assert r["Pclass"].why == (
        "The median of Fare is 60.29 when Pclass is 1, against 8.05 when it is 3 "
        "(η 0.59)."
    )
    assert r["Age"].spec.kind == "scatter"  # relationship
    assert r["Age"].why == "Fare tends to rise as Age rises (Spearman 0.14)."


def test_falling_numbers():
    x = np.repeat(np.arange(20.0), 2) + 0.5  # repeated values: not identifiers
    r = cr.rank(pd.DataFrame({"x": x, "y": 100 - x}), target="y")
    assert r["x"].why == "y tends to fall as x rises (Spearman 1.00)."


def test_multiclass_target_names_the_class_that_varies_most(penguins):
    r = cr.rank(penguins, target="species")
    assert r["island"].why.startswith(
        "species is Adelie for 100.0% of the rows where island is Torgersen"
    )
    assert r["flipper_length_mm"].why.startswith(
        "The median of flipper_length_mm is 216 when species is Gentoo"
    )
    assert (
        r["sex"].why
        == "Very weak association between sex and species (Cramér's V 0.00)."
    )


def test_equal_medians_still_name_two_groups(ranking):
    assert ranking["Age"].why == (
        "The median of Age is 28 when Survived is 0, against 28 when it is 1 (η 0.07)."
    )


def test_dates():
    day = pd.date_range("2026-01-01", periods=60, freq="D")
    value = np.repeat(np.arange(30.0), 2) + 0.5
    df = pd.DataFrame({"day": day, "value": value, "half": ["a"] * 30 + ["b"] * 30})
    by_value = cr.rank(df.drop(columns="half"), target="value")
    assert by_value["day"].spec.kind == "line_rolling"  # trend
    assert by_value["day"].why == "value tends to rise as day rises (Spearman 1.00)."
    by_half = cr.rank(df.drop(columns="value"), target="half", lang="fr")
    assert by_half["day"].spec.intent == "composition"
    assert by_half["day"].why == (
        "La médiane de day est de 14/02/2026 quand half vaut b, contre 15/01/2026 "
        "quand half vaut a (η 0,86)."
    )


def test_descriptions_and_labels_of_the_dictionary(titanic):
    dictionary = {
        "columns": {
            "Survived": {"description": "survival", "labels": {0: "no", 1: "yes"}},
            "Sex": {"labels": {"female": "women", "male": "men"}},
        }
    }
    r = cr.rank(titanic, "Survived", dictionary=dictionary)
    assert r["Sex"].why.startswith(
        "survival is yes for 74.2% of the rows where Sex is women, against 18.9% "
        "where it is men"
    )


def test_unknown_or_unranked_column(ranking):
    with pytest.raises(ValueError, match="Did you mean 'Sex'"):
        ranking["Sx"]
    with pytest.raises(ValueError, match="'Name' is not in the ranking"):
        ranking["Name"]
    with pytest.raises(ValueError, match="'Survived' is not in the ranking"):
        ranking["Survived"]
    with pytest.raises(IndexError):
        ranking[99]


def test_top_of_rank_limits_the_charts(titanic):
    r = cr.rank(titanic, "Survived", top=2)
    assert len(list(r)) == 2
    with pytest.raises(ValueError, match="'Fare' is not in the ranking"):
        r["Fare"]


def test_show_in_a_notebook(ranking, monkeypatch):
    shown = []
    monkeypatch.setattr("IPython.display.display", lambda page: shown.append(page.data))
    ranking.show(top=5)
    page = shown[0]
    assert page.count("plotly-graph-div") == 5
    assert "[4] Fare · " in page and "[5] " not in page
    assert "74.2%" in page and "Cramér&#x27;s V 0.54" in page
    assert "FitRank" in page


def test_show_everything_or_nothing(ranking, monkeypatch):
    shown = []
    monkeypatch.setattr("IPython.display.display", lambda page: shown.append(page.data))
    ranking.show(top=None)
    assert f"[{len(ranking) - 1}] " in shown[0]
    with pytest.raises(ValueError, match="top must be 1 or more"):
        ranking.show(top=0)


def test_show_without_a_notebook(ranking, monkeypatch, capsys):
    shown = []
    monkeypatch.setattr(cr.Chart, "show", lambda self: shown.append(self.title))
    monkeypatch.setitem(sys.modules, "IPython.display", None)
    ranking.show(top=2)
    assert len(shown) == 2
    assert "74.2%" in capsys.readouterr().out


def test_charts_do_not_modify_the_data(titanic):
    before = titanic.copy()
    r = cr.rank(titanic, target="Survived")
    for chart in r:
        assert chart.figure is not None and chart.why
    assert_frame_equal(titanic, before)


# --- 3.4: without a target, by visual interest -------------------------------


@pytest.fixture(scope="module")
def interest(titanic):
    return cr.rank(titanic)


def test_without_target_fare_and_cabin_come_first(interest):
    assert interest.target is None and interest.task is None
    assert tuple(interest.scores.columns) == INTEREST_COLUMNS
    assert list(interest.scores["variable"][:2]) == ["Fare", "Cabin"]
    assert interest.scores["score"].is_monotonic_decreasing
    assert interest.scores["score"].between(0, 1).all()


def test_without_target_every_score_has_its_reason(interest):
    reasons = interest.scores.set_index("variable")["reason"]
    assert reasons["Fare"] == "skewed (skewness 4.8), 13.0% extreme values"
    assert reasons["Cabin"] == "77.1% missing"
    assert reasons["Parch"] == "'0' holds 76.1% of the values"  # no "extremes"
    assert reasons["Ticket"] == "nothing unusual"


def test_without_target_identifiers_are_excluded(interest):
    assert interest.warnings == [
        "'PassengerId' excluded: identifier.",
        "'Name' excluded: free text.",
    ]
    assert "PassengerId" not in list(interest.scores["variable"])


def test_without_target_each_column_has_its_distribution_chart(interest):
    fare = interest["Fare"]
    assert fare is interest[0]
    assert fare.spec.y is None and fare.spec.kind == "histogram"
    assert fare.association is None and fare.target is None
    assert fare.why == "Fare: skewed (skewness 4.8), 13.0% extreme values."


def test_without_target_in_french(titanic):
    r = cr.rank(titanic, lang="fr")
    assert (
        r["Fare"].why
        == "Fare : asymétrique (asymétrie 4,8), 13,0 % de valeurs extrêmes."
    )
    assert r["Cabin"].why == "Cabin : 77,1 % de manquants."
    assert "distributions" in r.note


def test_without_target_display(interest, monkeypatch):
    text = repr(interest)
    assert text.startswith("Ranking of 10 columns by visual interest")
    assert "Visual interest" in interest._repr_html_()
    shown = []
    monkeypatch.setattr("IPython.display.display", lambda page: shown.append(page.data))
    interest.show(top=2)
    assert "[0] Fare · score 1.00" in shown[0] and "[1] Cabin · score 0.77" in shown[0]


def test_without_target_top_and_dates(titanic):
    assert len(cr.rank(titanic, top=3)) == 3
    day = pd.date_range("2026-01-01", periods=40, freq="D")
    r = cr.rank(pd.DataFrame({"day": day, "x": [1.5, 2.5] * 20}))
    assert r["day"].spec.intent == "trend"


def test_task_needs_a_target(titanic):
    with pytest.raises(ValueError, match="task= needs a target"):
        cr.rank(titanic, task="binary")


def test_interest_parts():
    assert combine([0.5, 0.5]) == 0.75
    assert combine([1.0, 0.3]) == 1.0
    balanced = cr.profile(pd.DataFrame({"g": ["a", "b"] * 20}))["g"]
    assert interest_parts(balanced) == {"missing": 0.0, "imbalance": 0.0}
