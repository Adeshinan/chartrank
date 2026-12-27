"""Gallery: the object returned by ``suggest()``.

A ``Gallery`` holds a few ``Chart`` objects, best first. Each ``Chart`` pairs a
``ChartSpec`` (what to draw) with the data, and draws its Plotly figure only
when it is first asked for (``.figure``).
"""

import html
from collections.abc import Iterator
from functools import cached_property
from typing import Any

from chartrank._messages import Messages
from chartrank.data import DataSource
from chartrank.dictionary import DictionarySource
from chartrank.explain import why
from chartrank.profile import Profile
from chartrank.recommend import recommend_with_profile
from chartrank.render.plotly import chart_title, render
from chartrank.spec import ChartSpec


class Chart:
    """One proposed chart: its description (``spec``) and its figure.

    Example:
        >>> import pandas as pd
        >>> df = pd.DataFrame({"Pclass": [1, 2, 3, 3], "Fare": [80.0, 21.5, 7.9, 8.1]})
        >>> chart = suggest(df, "Pclass", "Fare", "compare").best
        >>> chart  # only 4 rows: every point is shown (guard rule small_n)
        Chart(★ Strip plot (every point): Fare by Pclass)
        >>> chart.notes
        ('Only 4 rows: every point is shown.',)
    """  # noqa: E501

    def __init__(self, spec: ChartSpec, profile: Profile, lang: str = "en") -> None:
        self.spec = spec
        #: Profile of the columns drawn; ``profile.data`` holds their values.
        self.profile = profile
        self.lang = lang

    @cached_property
    def figure(self) -> Any:
        """The Plotly figure (``plotly.graph_objects.Figure``), drawn once."""
        return render(self.spec, self.profile.data)

    @cached_property
    def why(self) -> str:
        """What the chart is good for and when to avoid it, with your numbers."""
        return why(self.spec, self.profile, Messages(self.lang))

    @property
    def notes(self) -> tuple[str, ...]:
        """Facts shown under the chart: rows left out, log scale, top 10..."""
        return self.spec.notes

    @property
    def title(self) -> str:
        """Title of the chart, with ★ for the recommended one."""
        return chart_title(self.spec)

    def show(self) -> None:
        """Display this chart (in a notebook, or in the browser)."""
        self.figure.show()

    def __repr__(self) -> str:
        return f"Chart({self.title})"


class Gallery:
    """The charts proposed for one or two columns, the recommended one (★) first.

    Use ``g.best`` (or ``g[0]``) for the recommendation, ``g[i]`` for another
    proposal, ``len(g)`` for their number and ``g.show()`` to see them all.
    When ``suggest()`` was called without an intent, the charts are grouped by
    intent and each group gets a title.
    """

    def __init__(
        self, charts: list[Chart], grouped: bool = False, lang: str = "en"
    ) -> None:
        self._charts = charts
        #: True when the charts are grouped by intent (no intent was given).
        self.grouped = grouped
        #: Language of the explanations and notes.
        self.lang = lang

    @property
    def best(self) -> Chart:
        """The recommended chart (★)."""
        return self._charts[0]

    def __getitem__(self, index: int) -> Chart:
        return self._charts[index]

    def __len__(self) -> int:
        return len(self._charts)

    def __iter__(self) -> Iterator[Chart]:
        return iter(self._charts)

    def __repr__(self) -> str:
        lines = [f"Gallery of {len(self)} charts:"]
        for i, chart in enumerate(self):
            if self._starts_group(i):
                lines.append(f"  {chart.spec.intent}:")
            indent = "    " if self.grouped else "  "
            lines.append(f"{indent}[{i}] {chart.title}")
        return "\n".join(lines)

    def _starts_group(self, i: int) -> bool:
        """True if chart ``i`` is the first of its intent (grouped galleries)."""
        if not self.grouped:
            return False
        return i == 0 or self[i].spec.intent != self[i - 1].spec.intent

    def show(self) -> None:
        """Display all the charts as a grid (two per row).

        In a notebook (Jupyter, VS Code, Colab) the grid is shown inline,
        without any widget; elsewhere each chart opens in the browser.
        """
        try:
            from IPython.display import HTML, display
        except ImportError:
            for chart in self:
                chart.show()
            return
        # IPython's display functions have no type annotations
        display(HTML(self._repr_html_()))  # type: ignore[no-untyped-call]

    def _repr_html_(self) -> str:
        """HTML grid used by notebooks to display the gallery."""
        cells = []
        for i, chart in enumerate(self):
            if self._starts_group(i):
                # a title across the whole row: "distribution", "composition"...
                cells.append(
                    '<div style="grid-column:1/-1;font:700 16px sans-serif;'
                    f'margin:8px 4px 0">{html.escape(chart.spec.intent)}</div>'
                )
            cells.append(chart_cell(chart, f"[{i}] {chart.title}", chart.notes, i == 0))
        return grid(cells)


def chart_cell(
    chart: Chart, header: str, lines: tuple[str, ...] | list[str], first: bool
) -> str:
    """HTML of one chart in a grid: a header, the figure, then a few lines.

    ``first`` embeds plotly.js (no network call); the next cells reuse it.
    The recommended chart (★) gets a golden border.
    """
    figure_html = chart.figure.to_html(
        full_html=False,
        include_plotlyjs=first,
        default_width="100%",
        default_height="380px",
    )
    border = "3px solid #f2b705" if chart.spec.is_best else "1px solid #ddd"
    text = "".join(
        f'<div style="font:12px sans-serif;color:#555;margin:2px 8px">'
        f"{html.escape(line)}</div>"
        for line in lines
    )
    return (
        f'<div style="border:{border};border-radius:8px;padding:4px">'
        f'<div style="font:600 14px sans-serif;margin:4px 8px">'
        f"{html.escape(header)}</div>{figure_html}{text}</div>"
    )


def grid(cells: list[str]) -> str:
    """Cells side by side, two per row."""
    return (
        '<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));'
        f'gap:12px">{"".join(cells)}</div>'
    )


def suggest(
    data: DataSource,
    x: str,
    y: str | None = None,
    intent: str | None = None,
    *,
    dictionary: DictionarySource = None,
    lang: str = "en",
) -> Gallery:
    """Propose 1 to 5 charts for one or two columns, the best one first.

    Args:
        data: A DataFrame (never modified), or the path of a CSV, Excel or
            Parquet file. Text columns holding numbers, dates or yes/no
            answers are read as such.
        x: First column.
        y: Second column, or None to look at ``x`` alone.
        intent: ``"distribution"``, ``"compare"``, ``"relationship"``,
            ``"composition"`` or ``"trend"``. Without an intent, the charts
            are grouped by intent, at most 2 per intent.
        dictionary: Optional data dictionary: the path of a YAML file or a
            dict with a ``columns`` section (types, order, units, roles).
        lang: Language of the explanations (``.why``, ``explain()``) and of
            the notes: ``"en"`` (default) or ``"fr"``.

    Returns:
        A ``Gallery``: ``g.show()``, ``g.best``, ``g[i]``, ``g[i].figure``,
        ``g[i].why``.

    Raises:
        TypeError: If ``data`` is neither a DataFrame nor a path.
        ValueError: Unknown column, intent or language, impossible intent (the
            message lists the possible ones), or invalid dictionary.
    """
    specs, columns = recommend_with_profile(
        data, x, y, intent, function="suggest", dictionary=dictionary, lang=lang
    )
    # draw from the data as ChartRank reads it ("1 200,50" -> 1200.5)
    charts = [Chart(spec, columns, lang) for spec in specs]
    return Gallery(charts, grouped=intent is None, lang=lang)
