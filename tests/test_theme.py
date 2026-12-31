"""Tests for the theme, the readable titles and the cards of show() (task 4.1)."""

from collections.abc import Iterator

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import plotly.io as pio
import pytest

import chartrank as cr
from chartrank.render.plotly import render
from chartrank.render.theme import (
    ACCENT,
    BACKGROUND,
    MUTED,
    NAME,
    OKABE_ITO,
    TEXT,
    contrast_ratio,
    current_template,
)
from chartrank.spec import ChartSpec

TITANIC_DICTIONARY = {
    "columns": {
        "Fare": {"description": "Ticket price", "unit": "£"},
        "Pclass": {"description": "Class", "labels": {1: "1st", 2: "2nd", 3: "3rd"}},
    }
}


@pytest.fixture(autouse=True)
def default_theme() -> Iterator[None]:
    """Every test starts and ends with ChartRank's theme."""
    cr.set_theme()
    yield
    cr.set_theme()


# ---------------------------------------------------------------------------
# The template
# ---------------------------------------------------------------------------


def test_the_template_is_registered_without_becoming_plotlys_default() -> None:
    assert NAME in pio.templates
    assert pio.templates.default != NAME  # the user's other figures are left alone


def test_text_colours_are_readable() -> None:
    # WCAG AA: at least 4.5:1 for normal text
    assert contrast_ratio(TEXT, BACKGROUND) >= 4.5
    assert contrast_ratio(MUTED, BACKGROUND) >= 4.5


def test_contrast_ratio_of_known_pairs() -> None:
    assert contrast_ratio("#000000", "#FFFFFF") == pytest.approx(21)
    assert contrast_ratio("#FFFFFF", "#FFFFFF") == pytest.approx(1)
    assert contrast_ratio("#777777", "#FFFFFF") == pytest.approx(4.48, abs=0.01)


def test_palette_is_okabe_ito() -> None:
    assert len(set(OKABE_ITO)) == 7
    assert OKABE_ITO[0] == "#0072B2"
    assert OKABE_ITO[-1] == "#F0E442"  # yellow, hard to see on white, last


def test_figures_use_the_chartrank_template(titanic: pd.DataFrame) -> None:
    figure = cr.suggest(titanic, "Pclass", "Fare", "compare").best.figure
    assert list(figure.layout.template.layout.colorway) == list(OKABE_ITO)
    assert figure.layout.template.layout.font.color == TEXT


def test_plotly_express_groups_take_the_palette(titanic: pd.DataFrame) -> None:
    spec = ChartSpec(kind="grouped_bar", x="Pclass", y="Sex", intent="compare")
    colors = [trace.marker.color for trace in render(spec, titanic).data]
    assert colors == list(OKABE_ITO[:2])


def test_rendering_restores_plotly_express_defaults(titanic: pd.DataFrame) -> None:
    before = px.defaults.template
    render(ChartSpec(kind="box", x="Pclass", y="Fare", intent="c"), titanic)
    assert px.defaults.template == before


# ---------------------------------------------------------------------------
# set_theme()
# ---------------------------------------------------------------------------


def test_set_theme_changes_the_next_charts(titanic: pd.DataFrame) -> None:
    cr.set_theme("plotly_white")
    assert current_template() == "plotly_white"
    figure = cr.suggest(titanic, "Fare", intent="distribution").best.figure
    assert figure.layout.template == pio.templates["plotly_white"]


def test_set_theme_without_argument_comes_back_to_chartrank() -> None:
    cr.set_theme("simple_white")
    cr.set_theme()
    assert current_template() == NAME


def test_set_theme_accepts_a_template_object(titanic: pd.DataFrame) -> None:
    mine = go.layout.Template(layout={"font": {"family": "Georgia"}})
    cr.set_theme(mine)
    figure = cr.suggest(titanic, "Fare", intent="distribution").best.figure
    assert figure.layout.template.layout.font.family == "Georgia"


def test_unknown_template_suggests_the_closest_name() -> None:
    with pytest.raises(ValueError, match="Did you mean 'plotly_white'"):
        cr.set_theme("plotly_whit")


def test_set_theme_refuses_other_objects() -> None:
    with pytest.raises(TypeError, match="name of a Plotly template"):
        cr.set_theme(42)  # type: ignore[arg-type]


def test_figures_already_drawn_keep_their_theme(titanic: pd.DataFrame) -> None:
    chart = cr.suggest(titanic, "Fare", intent="distribution").best
    colorway = list(chart.figure.layout.template.layout.colorway)
    cr.set_theme("plotly_white")
    assert list(chart.figure.layout.template.layout.colorway) == colorway


# ---------------------------------------------------------------------------
# Titles and labels from the data dictionary
# ---------------------------------------------------------------------------


def test_titles_and_axes_come_from_the_dictionary(titanic: pd.DataFrame) -> None:
    g = cr.suggest(titanic, "Pclass", "Fare", "compare", dictionary=TITANIC_DICTIONARY)
    assert g.best.title == "★ Box plot: Ticket price (£) by Class (log scale)"
    figure = g.best.figure
    assert figure.layout.title.text == g.best.title
    assert figure.layout.xaxis.title.text == "Class"
    assert figure.layout.yaxis.title.text == "Ticket price (£)"


def test_coded_values_get_their_labels_in_natural_order(titanic: pd.DataFrame) -> None:
    g = cr.suggest(titanic, "Pclass", "Fare", "compare", dictionary=TITANIC_DICTIONARY)
    for chart in g:
        figure = chart.figure
        shown = figure.layout.xaxis.categoryarray or figure.data[0].x
        assert list(dict.fromkeys(shown)) == ["1st", "2nd", "3rd"], chart.spec.kind


def test_labels_keep_the_order_of_the_values_not_the_alphabet(
    titanic: pd.DataFrame,
) -> None:
    labels = {1: "Upper", 2: "Middle", 3: "Lower"}
    g = cr.suggest(
        titanic,
        "Pclass",
        "Fare",
        "compare",
        dictionary={"columns": {"Pclass": {"labels": labels}}},
    )
    assert list(g.best.figure.layout.xaxis.categoryarray) == [
        "Upper",
        "Middle",
        "Lower",
    ]


def test_declared_order_is_kept_with_labels(titanic: pd.DataFrame) -> None:
    dictionary = {
        "columns": {"Pclass": {"order": [3, 2, 1], "labels": {1: "1st", 3: "3rd"}}}
    }
    g = cr.suggest(titanic, "Pclass", "Fare", "compare", dictionary=dictionary)
    assert list(g.best.figure.layout.xaxis.categoryarray) == ["3rd", "2", "1st"]


def test_sorted_bars_stay_sorted_by_count_with_labels(titanic: pd.DataFrame) -> None:
    g = cr.suggest(titanic, "Pclass", dictionary=TITANIC_DICTIONARY)
    bars = next(chart for chart in g if chart.spec.kind == "bar_sorted")
    assert list(bars.figure.data[0].x) == ["3rd", "1st", "2nd"]  # 491, 216, 184


def test_a_binary_target_keeps_its_values_for_the_rate(titanic: pd.DataFrame) -> None:
    r = cr.rank(
        titanic,
        target="Survived",
        dictionary={"columns": {"Survived": {"labels": {0: "died", 1: "survived"}}}},
    )
    figure = r["Sex"].figure
    rates = dict(zip(figure.data[0].x, figure.data[0].y, strict=True))
    assert rates["female"] == pytest.approx(74.2, abs=0.05)
    assert figure.layout.yaxis.title.text == "% Survived = 1"


def test_labels_do_not_modify_the_data(titanic: pd.DataFrame) -> None:
    before = titanic.copy()
    g = cr.suggest(titanic, "Pclass", "Fare", dictionary=TITANIC_DICTIONARY)
    for chart in g:
        chart.figure  # noqa: B018 - draw every figure
    pd.testing.assert_frame_equal(titanic, before)


def test_same_titles_for_both_columns_keep_the_names(titanic: pd.DataFrame) -> None:
    dictionary = {
        "columns": {"Age": {"description": "Value"}, "Fare": {"description": "Value"}}
    }
    g = cr.suggest(titanic, "Age", "Fare", "relationship", dictionary=dictionary)
    assert g.best.figure.layout.xaxis.title.text == "Age"


# ---------------------------------------------------------------------------
# French titles and axes
# ---------------------------------------------------------------------------


def test_titles_and_axis_words_in_french(titanic: pd.DataFrame) -> None:
    g = cr.suggest(titanic, "Pclass", "Fare", "compare", lang="fr")
    assert g.best.title == "★ Boîte à moustaches : Fare par Pclass (échelle log)"
    assert "Barres de médiane" in repr(g)
    histogram = cr.suggest(titanic, "Age", intent="distribution", lang="fr").best
    assert histogram.figure.layout.yaxis.title.text == "effectif"


def test_axis_words_in_english(titanic: pd.DataFrame) -> None:
    median = render(
        ChartSpec(kind="bar_median", x="Pclass", y="Fare", intent="c"), titanic
    )
    assert median.layout.yaxis.title.text == "median Fare"
    histogram = render(
        ChartSpec(kind="histogram", x="Age", y=None, intent="d"), titanic
    )
    assert histogram.layout.yaxis.title.text == "count"


# ---------------------------------------------------------------------------
# Cards of show()
# ---------------------------------------------------------------------------


def test_cards_show_good_for_avoid_if_and_notes(titanic: pd.DataFrame) -> None:
    g = cr.suggest(titanic, "Pclass", "Fare", "compare")
    html = g._repr_html_()
    assert html.count(">Good for:") == len(g)
    assert html.count(">Avoid if:") == len(g)
    assert "<i>Fare on a log scale" in html
    assert html.count(f"3px solid {ACCENT}") == 1  # only the ★
    assert html.count('role="img" aria-label="[') == len(g)


def test_cards_in_french(titanic: pd.DataFrame) -> None:
    html = cr.suggest(titanic, "Pclass", "Fare", "compare", lang="fr")._repr_html_()
    assert "Bon pour :" in html
    assert "À éviter si :" in html


def test_card_hides_the_figure_title_without_changing_the_figure(
    titanic: pd.DataFrame,
) -> None:
    chart = cr.suggest(titanic, "Fare", intent="distribution").best
    chart._repr_html_()
    assert chart.figure.layout.title.text == "★ Histogram: Fare"


def test_a_chart_alone_is_shown_as_a_card(titanic: pd.DataFrame) -> None:
    chart = cr.suggest(titanic, "Fare", intent="distribution").best
    html = chart._repr_html_()
    assert "plotly-graph-div" in html
    assert "Good for:" in html
    assert "★ Histogram: Fare" in html


def test_ranking_cards_have_the_sentence_and_the_notes(titanic: pd.DataFrame) -> None:
    r = cr.rank(titanic, target="Survived")
    html = r._charts_html(list(r)[:2])
    assert html.count("plotly-graph-div") == 2
    assert "74.2%" in html
