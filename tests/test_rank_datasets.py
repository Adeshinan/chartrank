"""rank() on three datasets (acceptance criterion 12.2 of the specification).

One dataset per task: Titanic (binary), penguins (multiclass) and tips
(regression). In each one, the columns known to go with the target come
first, and a leak column added on purpose is flagged.
"""

import sys
from pathlib import Path

import pytest

import chartrank as cr
from chartrank.rank import LEAK_THRESHOLD

sys.path.insert(0, str(Path(__file__).parent / "golden"))

import golden  # noqa: E402


def ranked(r: cr.Ranking) -> list[str]:
    return [str(name) for name in r.scores["variable"]]


def check_leak(r: cr.Ranking, leak: str) -> None:
    """The leak column comes first, and the first warning names it."""
    assert ranked(r)[0] == leak
    assert r.scores["strength"][0] >= LEAK_THRESHOLD
    assert r.warnings[0].startswith(f"'{leak}' is almost perfectly associated")


@pytest.fixture(scope="module")
def titanic():
    return golden.load_data("titanic.csv")


@pytest.fixture(scope="module")
def penguins():
    return golden.load_data("penguins.csv")


@pytest.fixture(scope="module")
def tips():
    return golden.load_data("tips.csv")


# --- Titanic: binary classification -----------------------------------------


def test_titanic_sex_and_class_come_first(titanic):
    r = cr.rank(titanic, target="Survived")
    assert r.task == "binary"
    assert ranked(r)[:2] == ["Sex", "Pclass"]


def test_titanic_leak_is_flagged(titanic):
    # the lifeboat is only known after the sinking: it gives the answer away
    lifeboat = titanic["Survived"].map({1: "boat", 0: "none"})
    r = cr.rank(titanic.assign(lifeboat=lifeboat), target="Survived")
    check_leak(r, "lifeboat")
    assert ranked(r)[1:3] == ["Sex", "Pclass"]


# --- penguins: multiclass ---------------------------------------------------

MEASURES = ["flipper_length_mm", "bill_length_mm", "bill_depth_mm", "body_mass_g"]


def test_penguins_measures_come_before_island_and_year(penguins):
    r = cr.rank(penguins, target="species")
    assert r.task == "multiclass"
    assert set(ranked(r)[:4]) == set(MEASURES)
    assert ranked(r)[4:] == ["island", "sex", "year"]


def test_penguins_leak_is_flagged(penguins):
    code = penguins["species"].map({"Adelie": "A", "Chinstrap": "C", "Gentoo": "G"})
    r = cr.rank(penguins.assign(species_code=code), target="species")
    check_leak(r, "species_code")


# --- tips: regression -------------------------------------------------------


def test_tips_total_bill_comes_first(tips):
    r = cr.rank(tips, target="tip")
    assert r.task == "regression"
    assert ranked(r)[:2] == ["total_bill", "size"]
    assert r["total_bill"].spec.kind == "scatter"


def test_tips_leak_is_flagged(tips):
    r = cr.rank(tips.assign(tip_cents=tips["tip"] * 100), target="tip")
    check_leak(r, "tip_cents")
    assert ranked(r)[1] == "total_bill"


# --- every dataset: a sentence and a chart for each column -------------------


@pytest.mark.parametrize(
    ("name", "target"),
    [("titanic", "Survived"), ("penguins", "species"), ("tips", "tip")],
)
def test_every_column_has_a_chart_and_a_sentence(name, target, request):
    r = cr.rank(request.getfixturevalue(name), target=target)
    for chart in r:
        assert chart.figure.data
        assert chart.why.endswith(".")
        assert "caus" not in chart.why.lower()
