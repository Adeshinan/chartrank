"""The ChartRank look: a Plotly template shared by every chart (EF-55, ENF-10).

The template ``chartrank`` sets the font, light grids, margins and a palette
that people with a colour vision deficiency can tell apart (Okabe-Ito). It is
registered in ``plotly.io.templates`` when ChartRank is imported, without
becoming Plotly's default: the user's other figures are left alone.

``set_theme()`` chooses another template for the charts drawn afterwards,
e.g. ``set_theme("plotly_white")``; ``set_theme()`` comes back to ChartRank's.
"""

import plotly.graph_objects as go
import plotly.io as pio

from chartrank._validation import check_choice

#: Okabe & Ito (2008) palette, told apart with any colour vision. Yellow,
#: hard to see on white, comes last; black is left out (it reads as text).
OKABE_ITO = (
    "#0072B2",  # blue
    "#E69F00",  # orange
    "#009E73",  # bluish green
    "#D55E00",  # vermillion
    "#CC79A7",  # reddish purple
    "#56B4E9",  # sky blue
    "#F0E442",  # yellow
)

#: Text, secondary text (notes, ticks), grids and background.
TEXT = "#222222"
MUTED = "#555555"
GRID = "#E6E6E6"
BACKGROUND = "#FFFFFF"
#: Colour of the recommended chart (★): its border in ``g.show()``.
ACCENT = "#E69F00"
#: Fonts tried in this order; every system has the last one.
FONT = "Inter, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"

#: Light to dark blue, for counts (heatmaps): more is darker.
SEQUENTIAL = ((0.0, "#F2F7FB"), (0.5, "#56B4E9"), (1.0, "#0072B2"))

#: Name under which the template is registered in ``plotly.io.templates``.
NAME = "chartrank"

_AXIS = {
    "showgrid": True,
    "gridcolor": GRID,
    "zeroline": False,
    "showline": True,
    "linecolor": "#BBBBBB",
    "ticks": "outside",
    "tickcolor": "#BBBBBB",
    "tickfont": {"color": MUTED},
    "title": {"standoff": 8},
    "automargin": True,
}

TEMPLATE = go.layout.Template(
    layout={
        "font": {"family": FONT, "size": 13, "color": TEXT},
        "title": {"x": 0, "xanchor": "left", "font": {"size": 16}},
        "paper_bgcolor": BACKGROUND,
        "plot_bgcolor": BACKGROUND,
        "colorway": list(OKABE_ITO),
        "colorscale": {"sequential": [list(step) for step in SEQUENTIAL]},
        "margin": {"t": 56, "r": 16, "b": 48, "l": 56},
        "xaxis": _AXIS,
        "yaxis": _AXIS,
        "legend": {"bgcolor": "rgba(0,0,0,0)", "font": {"color": MUTED}},
        "hoverlabel": {"font": {"family": FONT}},
        "bargap": 0.2,
    }
)
pio.templates[NAME] = TEMPLATE

_current: dict[str, str | go.layout.Template] = {"template": NAME}


def set_theme(template: str | go.layout.Template = NAME) -> None:
    """Choose the Plotly template of the charts drawn from now on.

    Args:
        template: The name of a Plotly template (``"plotly_white"``,
            ``"simple_white"``...), a ``plotly.graph_objects.layout.Template``,
            or ``"chartrank"`` (the default) to come back to ChartRank's look.

    Raises:
        ValueError: If no template has this name (the closest names are
            suggested).

    The charts already drawn keep their look; ``.figure`` stays a Plotly
    figure, so ``fig.update_layout(template=...)`` also works on one chart.

    Example:
        >>> set_theme("plotly_white")
        >>> current_template()
        'plotly_white'
        >>> set_theme()  # back to ChartRank's look
    """
    if isinstance(template, str):
        check_choice(template, list(pio.templates), "Plotly template")
    elif not isinstance(template, go.layout.Template):
        raise TypeError(
            "set_theme() expects the name of a Plotly template, such as "
            f"'plotly_white', or a plotly Template; got {type(template).__name__}."
        )
    _current["template"] = template


def current_template() -> str | go.layout.Template:
    """The template chosen with ``set_theme()`` (``"chartrank"`` by default)."""
    return _current["template"]


def contrast_ratio(foreground: str, background: str) -> float:
    """WCAG contrast ratio of two ``#RRGGBB`` colours, from 1 to 21.

    Text is easy to read from 4.5 (WCAG level AA for normal text).

    Example:
        >>> round(contrast_ratio("#000000", "#FFFFFF"), 1)
        21.0
    """
    lighter, darker = sorted(
        (_luminance(foreground), _luminance(background)), reverse=True
    )
    return (lighter + 0.05) / (darker + 0.05)


def _luminance(color: str) -> float:
    """Relative luminance of a colour (WCAG 2 definition)."""
    channels = [int(color.lstrip("#")[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels
    ]
    red, green, blue = linear
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue
