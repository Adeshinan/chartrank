"""Explanations: real numbers, two languages, no claim of causality (2.5)."""

import re
import string
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

import chartrank as cr
from chartrank._messages import LANGUAGES, Messages, load_templates
from chartrank.explain import _FACTS
from chartrank.render.plotly import KIND_LABELS

sys.path.insert(0, str(Path(__file__).parent / "golden"))

import golden  # noqa: E402

PAIRS = golden.load_pairs()


@pytest.fixture(scope="module")
def titanic():
    return golden.load_data("titanic.csv")


def fields(template):
    return {name for _, name, _, _ in string.Formatter().parse(template) if name}


# --- templates -------------------------------------------------------------


def test_languages_have_the_same_keys_and_the_same_values():
    en, fr = load_templates("en"), load_templates("fr")
    assert en.keys() == fr.keys()
    different = [key for key in en if fields(en[key]) != fields(fr[key])]
    assert different == []


@pytest.mark.parametrize("lang", LANGUAGES)
def test_no_template_claims_a_cause(lang):
    guilty = [k for k, text in load_templates(lang).items() if "caus" in text.lower()]
    assert guilty == []


@pytest.mark.parametrize("section", ["kinds", "good_for", "avoid_if"])
def test_every_chart_kind_has_its_templates(section):
    keys = {k.split(".")[1] for k in load_templates("en") if k.startswith(section)}
    assert keys == set(KIND_LABELS) == set(_FACTS)


# --- number formats --------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "unit", "en", "fr"),
    [
        (14.4542, "", "14.45", "14,45"),
        (32.2042, "£", "£32.20", "32,20 £"),
        (-5.5, "£", "-£5.50", "-5,50 £"),
        (1234567.0, "", "1,234,567", "1 234 567"),
        (1234.56, "kg", "1,234.6 kg", "1 234,6 kg"),
        (12.5, "%", "12.50%", "12,50 %"),
        (0.00042, "", "0.00042", "0,00042"),
        (float("nan"), "£", "-", "-"),
    ],
)
def test_number_formats(value, unit, en, fr):
    assert Messages("en").number(value, unit) == en
    assert Messages("fr").number(value, unit) == fr


def test_dates_follow_the_language():
    day = pd.Timestamp("2026-12-31")
    assert Messages("en").day(day) == "2026-12-31"
    assert Messages("fr").day(day) == "31/12/2026"


# --- chart.why -------------------------------------------------------------


def test_titanic_shows_the_median_and_the_mean(titanic):
    best = cr.suggest(titanic, "Pclass", "Fare", "compare").best
    assert "median 14.45, mean 32.20" in best.why
    assert "from 8.05 ('3') to 60.29 ('1')" in best.why
    assert best.why.startswith("Good for: ")
    assert "\nAvoid if: " in best.why


def test_why_in_french_with_the_dictionary(titanic):
    dictionary = {
        "columns": {
            "Fare": {"description": "Prix du billet", "unit": "£"},
            "Pclass": {"labels": {1: "1re", 2: "2e", 3: "3e"}},
        }
    }
    g = cr.suggest(titanic, "Pclass", "Fare", dictionary=dictionary, lang="fr")
    box = next(c for c in g if c.spec.kind == "box")
    assert "médiane 14,45 £, moyenne 32,20 £" in box.why
    assert "de 8,05 £ (« 3e ») à 60,29 £ (« 1re »)" in box.why
    assert "Prix du billet" in box.why
    assert "Good for" not in box.why


def test_the_mean_is_not_blamed_when_the_values_are_symmetric(titanic):
    for chart in cr.suggest(titanic, "Sex", "Age", "distribution"):
        assert "misleading" not in chart.why


def test_numbers_match_pandas(titanic):
    grid = pd.crosstab(titanic["Sex"], titanic["Embarked"], normalize="index")["S"]
    g = cr.suggest(titanic, "Sex", "Embarked", "composition")
    chart = next(c for c in g if c.spec.kind == "stacked_bar_100")
    assert f"from {grid.min():.1%} to {grid.max():.1%}" in chart.why


def test_spearman_ignores_the_shape_of_the_link():
    x = np.linspace(0.1, 9.9, 60)
    chart = cr.suggest(pd.DataFrame({"x": x, "y": np.exp(x)}), "x", "y").best
    assert "Spearman correlation 1.00" in chart.why


def test_small_groups_are_flagged_with_their_label():
    groups = [1] * 98 + [2] * 2
    df = pd.DataFrame({"g": groups, "v": np.linspace(0.5, 9.5, 100)})
    labels = {"columns": {"g": {"labels": {1: "big", 2: "tiny"}}}}
    chart = cr.suggest(df, "g", "v", "compare", dictionary=labels).best
    assert "Be careful: group 'tiny' of g holds only 2.0% of the rows (2)" in chart.why


def test_no_complete_row_is_said_plainly():
    df = pd.DataFrame({"g": ["a", "b", "c", "d"] * 10, "v": np.linspace(0.5, 9.5, 40)})
    df.loc[df["g"].isin(["a", "b"]), "v"] = np.nan
    df.loc[df["g"].isin(["c", "d"]), "g"] = None
    g = cr.suggest(df, "g", "v", "compare")
    assert g.best.why == cr.explain(g)
    assert "0 rows" in g.best.why


# --- explain(gallery) ------------------------------------------------------


def test_explain_compares_the_star_with_the_next_chart(titanic):
    g = cr.suggest(titanic, "Pclass", "Fare", "compare")
    text = cr.explain(g)
    assert text.startswith("★ Box plot rather than violin plot: ")
    assert "median 14.45, mean 32.20" in text


# --- the 30 golden pairs and one-variable charts ---------------------------


def check_gallery(gallery):
    text = cr.explain(gallery)
    assert text.startswith("★ ")
    for chart in gallery:
        assert re.search(r"\d", chart.why), chart
        text += chart.why
    for bad in ("caus", "nan", "{", "}"):
        assert bad not in text.lower()


@pytest.mark.parametrize("lang", LANGUAGES)
@pytest.mark.parametrize("pair", PAIRS, ids=lambda pair: str(pair["id"]))
def test_every_golden_chart_is_explained_with_numbers(pair, lang):
    data = golden.load_data(pair["data"])
    check_gallery(cr.suggest(data, pair["x"], pair["y"], pair["intent"], lang=lang))


@pytest.mark.parametrize("lang", LANGUAGES)
@pytest.mark.parametrize(
    "x", ["Fare", "Age", "Sex", "Survived", "Pclass", "Embarked", "Cabin"]
)
def test_one_variable_charts_are_explained(titanic, x, lang):
    check_gallery(cr.suggest(titanic, x, lang=lang))


@pytest.mark.parametrize("lang", LANGUAGES)
@pytest.mark.parametrize("n", [2, 40, 6000])
def test_every_pair_of_types_is_explained(n, lang):
    """All types against all types, at sizes that trigger different guards."""
    rng = np.random.default_rng(0)
    df = pd.DataFrame(
        {
            "number": rng.exponential(10, n) + 0.123,
            "constant": np.full(n, 2.5),
            "group": rng.choice(["a", "b", "c"], n),
            "many": rng.choice([f"v{i}" for i in range(25)], n),
            "flag": rng.random(n) > 0.5,
            "date": pd.date_range("2020-01-01", periods=n, freq="6h"),
        }
    )
    explained = 0
    for x in df:
        for y in [None, *df]:
            if x == y:
                continue
            try:
                gallery = cr.suggest(df, x, y, lang=lang)
            except ValueError:  # an impossible pair, refused with a message
                continue
            for chart in gallery:
                assert chart.why
            assert cr.explain(gallery).startswith("★ ")
            explained += 1
    assert explained


# --- language and data -----------------------------------------------------


def test_notes_follow_the_language(titanic):
    g = cr.suggest(titanic, "Sex", "Age", "compare", lang="fr")
    assert "177 lignes sans Age exclues." in g.best.notes


def test_unknown_language_suggests_the_known_ones(titanic):
    with pytest.raises(ValueError, match="'fr'"):
        cr.suggest(titanic, "Sex", lang="frr")


def test_explaining_never_changes_the_data(titanic):
    before = titanic.copy()
    g = cr.suggest(titanic, "Pclass", "Fare")
    cr.explain(g)
    assert all(chart.why for chart in g)
    assert_frame_equal(titanic, before)


def test_rate_by_group_is_explained(titanic):
    from chartrank.recommend import recommend_with_profile

    specs, columns = recommend_with_profile(
        titanic, "Sex", "Survived", "compare", first=("bar_rate",)
    )
    chart = cr.Chart(specs[0], columns)
    assert "the share of Survived = 1 in each of the 2 groups of Sex" in chart.why
    assert "from 18.9% ('male') to 74.2% ('female')" in chart.why
    french = cr.Chart(specs[0], columns, "fr")
    assert "de 18,9 % (« male ») à 74,2 % (« female »)" in french.why
