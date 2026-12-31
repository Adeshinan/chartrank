"""Plotly backend: ChartSpec + DataFrame -> plotly.graph_objects.Figure.

One small function per chart kind, registered in ``RENDERERS``. Each function
works on a copy of the column(s) without missing values: the user's
DataFrame is never modified.

``render()`` first makes the data readable with the data dictionary (column
descriptions and units as axis titles, labels of coded values, e.g. 1 ->
"1st"), then draws the chart with the theme chosen by ``set_theme()``.
"""

import dataclasses
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, cast

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from chartrank._messages import Messages, load_templates
from chartrank.catalog import plot_type
from chartrank.dictionary import ColumnInfo, Dictionary
from chartrank.profile import ColumnProfile, Profile
from chartrank.render.theme import current_template
from chartrank.spec import ChartSpec
from chartrank.target import positive_class

Renderer = Callable[[ChartSpec, pd.DataFrame, Messages], go.Figure]

#: Human-readable name of each chart kind, in English (``titles`` section of
#: ``locales/en.yaml``; ``chart_title`` uses the user's language).
KIND_LABELS: dict[str, str] = {
    key.removeprefix("titles."): text
    for key, text in load_templates("en").items()
    if key.startswith("titles.")
    and key not in ("titles.one", "titles.two", "titles.log")
}

#: Kinds whose y column is a binary target: its values stay as they are,
#: because the rate is computed on them.
_RATE_KINDS = ("rate_by_bin", "bar_rate")

RENDERERS: dict[str, Renderer] = {}


def render(
    spec: ChartSpec,
    df: pd.DataFrame,
    columns: Profile | None = None,
    lang: str = "en",
) -> go.Figure:
    """Draw ``spec`` with the data of ``df`` and return a Plotly figure.

    Args:
        spec: What to draw.
        df: The data (never modified).
        columns: Profile of the columns drawn: its data dictionary gives the
            axis titles and the labels of the values. None: column names.
        lang: Language of the chart title and of the axis words
            ("count", "density"...): ``"en"`` or ``"fr"``.

    Raises:
        ValueError: If no renderer exists for ``spec.kind``.
    """
    renderer = RENDERERS.get(spec.kind)
    if renderer is None:
        raise ValueError(
            f"No Plotly renderer for chart kind '{spec.kind}'. "
            f"Known kinds: {', '.join(sorted(RENDERERS))}."
        )
    words = Messages(lang)
    drawn, data = readable(spec, df, columns)
    template = current_template()
    with _express_template(template):
        figure = renderer(drawn, data, words)
    figure.update_layout(template=template)
    # transforms decided by the guard rules
    for (axis,) in spec.get("log"):
        if axis == "x":
            figure.update_xaxes(type="log")
        else:
            figure.update_yaxes(type="log")
    for (opacity,) in spec.get("opacity"):
        figure.update_traces(marker_opacity=opacity, selector={"mode": "markers"})
    dictionary = None if columns is None else columns.dictionary
    figure.update_layout(title=chart_title(spec, lang, dictionary))
    return figure


def chart_title(
    spec: ChartSpec, lang: str = "en", dictionary: Dictionary | None = None
) -> str:
    """Title shown above the chart, with ★ for the recommended one.

    Example:
        >>> spec = ChartSpec(kind="box", x="Pclass", y="Fare", intent="c", rank=1)
        >>> chart_title(spec)
        '★ Box plot: Fare by Pclass'
        >>> chart_title(spec, "fr")
        '★ Boîte à moustaches : Fare par Pclass'
    """
    words = Messages(lang)
    names = titles(spec, dictionary)
    key = f"titles.{spec.kind}"
    values = {
        "star": "★ " if spec.is_best else "",
        "label": words.say(key) if key in words.templates else spec.kind,
        "x": names[spec.x],
        "scale": words.say("titles.log") if spec.get("log") else "",
    }
    if spec.y is None:
        return words.say("titles.one", **values)
    return words.say("titles.two", y=names[spec.y], **values)


def titles(spec: ChartSpec, dictionary: Dictionary | None) -> dict[str, str]:
    """Readable name of each column of the spec: "Ticket price (£)".

    The description and the unit of the data dictionary, else the column
    name. If both columns would get the same title, their names are kept.
    """
    names = [spec.x] if spec.y is None else [spec.x, spec.y]
    if dictionary is None:
        return {name: name for name in names}
    result = {name: dictionary[name].title(name) for name in names}
    if len(set(result.values())) < len(names):
        return {name: name for name in names}
    return result


def readable(
    spec: ChartSpec, df: pd.DataFrame, columns: Profile | None
) -> tuple[ChartSpec, pd.DataFrame]:
    """The spec and the data as they must be drawn (a new DataFrame).

    The columns are renamed after their readable titles, so that every axis,
    legend and hover text shows them; coded categories get their labels
    (1 -> "1st"), in the natural order of the values (1, 2, 3).
    """
    names = [spec.x] if spec.y is None else [spec.x, spec.y]
    data = df[names]
    if columns is None:
        return spec, data
    dictionary = columns.dictionary
    drawn = spec
    for role, name in zip(("x", "y"), names, strict=False):
        info = dictionary[name]
        if info.labels and _has_labels(spec, role, columns[name]):
            data = data.assign(**{name: _with_labels(data[name], info)})
            drawn = _relabel_order(drawn, role, info)
    names_drawn = titles(spec, dictionary)
    drawn = dataclasses.replace(
        drawn,
        x=names_drawn[spec.x],
        y=None if spec.y is None else names_drawn[spec.y],
    )
    return drawn, data.rename(columns=names_drawn)


def _has_labels(spec: ChartSpec, role: str, column: ColumnProfile) -> bool:
    """True if the values of this column are drawn as labels (bars, groups)."""
    if role == "y" and spec.kind in _RATE_KINDS:
        return False
    return plot_type(column.type, column.distinct) in ("category", "boolean")


def _with_labels(series: "pd.Series[Any]", info: ColumnInfo) -> "pd.Series[Any]":
    """The labels of the values, as categories kept in the order of the values."""
    values = list(series.dropna().unique())
    try:
        values = sorted(values)
    except TypeError:  # mixed types: sort as text
        values = sorted(values, key=str)
    order = list(dict.fromkeys(info.label_of(value) for value in values))
    labels = series.map(lambda value: info.label_of(value), na_action="ignore")
    return pd.Series(
        pd.Categorical(labels, categories=order), index=series.index, name=series.name
    )


def _relabel_order(spec: ChartSpec, role: str, info: ColumnInfo) -> ChartSpec:
    """The ``order`` transform of a labelled column, written with the labels."""

    def relabel(transform: tuple[Any, ...]) -> tuple[Any, ...]:
        if transform[0] != "order" or transform[1] != role:
            return transform
        labels = dict.fromkeys(info.label_of(value) for value in transform[2])
        return ("order", role, tuple(labels))

    return dataclasses.replace(
        spec, transforms=tuple(relabel(t) for t in spec.transforms)
    )


@contextmanager
def _express_template(template: Any) -> Iterator[None]:
    """Let plotly.express pick its colours from ``template``, then restore.

    plotly.express writes the colours of each group into the traces when it
    builds them: changing the template afterwards would not recolour them.
    """
    previous = px.defaults.template
    px.defaults.template = template
    try:
        yield
    finally:
        px.defaults.template = previous


def _register(kind: str) -> Callable[[Renderer], Renderer]:
    """Decorator: add a renderer to ``RENDERERS`` under ``kind``."""

    def decorator(function: Renderer) -> Renderer:
        RENDERERS[kind] = function
        return function

    return decorator


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _data(spec: ChartSpec, df: pd.DataFrame) -> pd.DataFrame:
    """The column(s) of the spec, without missing values (a new DataFrame).

    With a ``top_n`` transform, only the most frequent labels of that column
    are kept; the others become "Other".
    """
    columns = [spec.x] if spec.y is None else [spec.x, spec.y]
    data = df[columns].dropna()
    for role, n in spec.get("top_n"):
        column = getattr(spec, role)
        labels = data[column].astype(str)
        kept = labels.value_counts().index[:n]
        data = data.assign(**{column: labels.where(labels.isin(kept), "Other")})
    return data


def _as_labels(series: "pd.Series[Any]") -> "pd.Series[Any]":
    """Values as text, so that Plotly draws them as categories (1, 2, 3 -> "1"...)."""
    return series.astype(str)


def _order(spec: ChartSpec, role: str, series: "pd.Series[Any]") -> list[str]:
    """Order of the labels of a category column.

    The order chosen by the guard rule ``natural_order`` (declared order,
    days, months, or frequency) if any; otherwise the sorted values, so that
    numbers keep their order (1st, 2nd, 3rd class...).
    """
    if isinstance(series.dtype, pd.CategoricalDtype):  # labels of the dictionary
        present = set(series.astype(str))
        default = [str(c) for c in series.cat.categories if str(c) in present]
    else:
        values = list(series.unique())
        try:
            default = [str(value) for value in sorted(values)]
        except TypeError:  # mixed types: sort as text
            default = sorted(str(value) for value in values)
    for args in spec.get("order"):
        if args[0] == role:
            declared = [label for label in args[1] if label in default]
            return declared + [label for label in default if label not in declared]
    return default


def _with_counts(
    spec: ChartSpec, labels: "pd.Series[Any]", order: list[str]
) -> tuple["pd.Series[Any]", list[str]]:
    """With a ``counts`` transform, add each group's size: "Q (n=77)"."""
    if not spec.get("counts"):
        return labels, order
    sizes = labels.value_counts()
    named = {label: f"{label} (n={sizes[label]})" for label in order}
    return labels.map(named), [named[label] for label in order]


def _by_group(
    spec: ChartSpec, df: pd.DataFrame
) -> tuple[pd.DataFrame, dict[str, list[str]]]:
    """Data with x as text labels, and the natural order of those labels.

    The order must be computed on the original values (1 < 2 < 10) and the
    column passed to Plotly by NAME: Plotly ignores ``category_orders`` for a
    column passed as a Series.
    """
    data = _data(spec, df)
    order = _order(spec, "x", data[spec.x])
    labels, order = _with_counts(spec, _as_labels(data[spec.x]), order)
    return data.assign(**{spec.x: labels}), {spec.x: order}


def _period(dates: "pd.Series[Any]") -> "pd.Series[Any]":
    """Group dates by week, month or year depending on the time span."""
    span_days = (dates.max() - dates.min()).days
    freq = "W" if span_days <= 92 else "M" if span_days <= 3 * 366 else "Y"
    return cast("pd.Series[Any]", dates.dt.to_period(freq).dt.to_timestamp())


def _counted(words: Messages) -> dict[str, str]:
    """plotly.express ``labels=``: the "count" column, in the user's language."""
    return {"count": words.say("axes.count")}


def _y(spec: ChartSpec) -> str:
    """The y column (every two-variable chart has one)."""
    if spec.y is None:
        raise ValueError(f"Chart kind '{spec.kind}' needs a y column.")
    return spec.y


# ---------------------------------------------------------------------------
# One numeric column: distribution
# ---------------------------------------------------------------------------


@_register("histogram")
def _histogram(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    return px.histogram(_data(spec, df), x=spec.x).update_yaxes(
        title=words.say("axes.count")
    )


@_register("box_single")
def _box_single(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    return px.box(_data(spec, df), y=spec.x)


@_register("violin_single")
def _violin_single(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    return px.violin(_data(spec, df), y=spec.x, box=True)


@_register("density")
def _density(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    sample = _data(spec, df)[spec.x].to_numpy(dtype=float)
    grid = np.linspace(sample.min(), sample.max(), 200)
    density = _gaussian_kde(sample, grid)
    figure = go.Figure()
    if density is not None:
        figure.add_trace(go.Scatter(x=grid, y=density, mode="lines", name=spec.x))
    return figure.update_layout(
        xaxis_title=spec.x, yaxis_title=words.say("axes.density")
    )


@_register("ecdf")
def _ecdf(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    # share of the values below each value: reads medians and percentiles
    return px.ecdf(_data(spec, df), x=spec.x).update_yaxes(
        title=words.say("axes.share_below"), range=[0, 1]
    )


# ---------------------------------------------------------------------------
# One category (or boolean, ordinal): distribution and composition
# ---------------------------------------------------------------------------

#: Bars shown by "bar_top"; the other categories are summed in "Other".
TOP_N = 10


def _value_counts(spec: ChartSpec, df: pd.DataFrame) -> "pd.Series[int]":
    """Number of rows per value, values as text.

    The most frequent first, unless the guard rules chose a natural order
    (declared order, days, months).
    """
    counts = _as_labels(_data(spec, df)[spec.x]).value_counts()
    if spec.get("order"):
        counts = counts.reindex(_order(spec, "x", pd.Series(counts.index)))
    return counts


def _natural_counts(spec: ChartSpec, df: pd.DataFrame) -> "pd.Series[int]":
    """Number of rows per value, in the natural order of the values."""
    values = _data(spec, df)[spec.x]
    counts = _as_labels(values).value_counts()
    return counts.reindex(_order(spec, "x", values))


@_register("bar_sorted")
def _bar_sorted(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    counts = _value_counts(spec, df)
    return go.Figure(go.Bar(x=list(counts.index), y=counts)).update_layout(
        xaxis_title=spec.x, yaxis_title=words.say("axes.count"), xaxis_type="category"
    )


@_register("bar_100")
def _bar_100(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    counts = _value_counts(spec, df)
    shares = 100 * counts / counts.sum()
    figure = go.Figure(
        [
            go.Bar(x=[share], y=[spec.x], name=label, orientation="h")
            for label, share in shares.items()
        ]
    )
    return figure.update_layout(
        barmode="stack", xaxis_title=words.say("axes.rows"), xaxis_range=[0, 100]
    )


@_register("donut")
def _donut(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    counts = _value_counts(spec, df)
    # sort=False keeps the most frequent slice first; never more than 5 slices
    return go.Figure(
        go.Pie(labels=list(counts.index), values=counts, hole=0.5, sort=False)
    )


@_register("bar_top")
def _bar_top(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    counts = _value_counts(spec, df)
    top, rest = counts.iloc[:TOP_N], counts.iloc[TOP_N:]
    if len(rest):
        other = pd.Series({words.say("axes.other_values", len(rest)): rest.sum()})
        top = pd.concat([top, other])
    return go.Figure(go.Bar(x=top, y=list(top.index), orientation="h")).update_layout(
        xaxis_title=words.say("axes.count"),
        yaxis_title=spec.x,
        yaxis_autorange="reversed",  # the most frequent at the top
        yaxis_type="category",
    )


@_register("treemap")
def _treemap(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    counts = _value_counts(spec, df)
    return go.Figure(
        go.Treemap(
            labels=list(counts.index),
            parents=[""] * len(counts),
            values=counts,
            textinfo="label+value+percent root",
        )
    )


@_register("bar_ordered")
def _bar_ordered(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    counts = _natural_counts(spec, df)
    return go.Figure(go.Bar(x=list(counts.index), y=counts)).update_layout(
        xaxis_title=spec.x, yaxis_title=words.say("axes.count"), xaxis_type="category"
    )


@_register("bar_cumulative")
def _bar_cumulative(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    counts = _natural_counts(spec, df)
    cumulative = 100 * counts.cumsum() / counts.sum()
    return go.Figure(go.Bar(x=list(cumulative.index), y=cumulative)).update_layout(
        xaxis_title=spec.x,
        yaxis_title=words.say("axes.rows_up_to"),
        yaxis_range=[0, 100],
        xaxis_type="category",
    )


# ---------------------------------------------------------------------------
# One date: trend
# ---------------------------------------------------------------------------


def _count_per_period(spec: ChartSpec, df: pd.DataFrame) -> pd.DataFrame:
    dates = _data(spec, df)[spec.x]
    counts = dates.groupby(_period(dates)).size()
    return counts.rename_axis("period").reset_index(name="count")


@_register("count_line")
def _count_line(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    return px.line(
        _count_per_period(spec, df), x="period", y="count", labels=_counted(words)
    ).update_xaxes(title=spec.x)


@_register("count_bar_period")
def _count_bar_period(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    return px.bar(
        _count_per_period(spec, df), x="period", y="count", labels=_counted(words)
    ).update_xaxes(title=spec.x)


# ---------------------------------------------------------------------------
# Category x numeric: compare and distribution
# ---------------------------------------------------------------------------


@_register("box")
def _box(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    data, order = _by_group(spec, df)
    return px.box(data, x=spec.x, y=_y(spec), category_orders=order)


@_register("violin")
def _violin(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    data, order = _by_group(spec, df)
    return px.violin(data, x=spec.x, y=_y(spec), box=True, category_orders=order)


@_register("bar_median")
def _bar_median(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    data, orders = _by_group(spec, df)
    order = orders[spec.x]
    by_group = data.groupby(spec.x)[_y(spec)]
    q1, median, q3 = (
        by_group.quantile(0.25).reindex(order),
        by_group.median().reindex(order),
        by_group.quantile(0.75).reindex(order),
    )
    return go.Figure(
        go.Bar(
            x=[str(value) for value in median.index],
            y=median,
            # error bars from the 1st to the 3rd quartile (no random resampling)
            error_y={
                "type": "data",
                "symmetric": False,
                "array": q3 - median,
                "arrayminus": median - q1,
            },
        )
    ).update_layout(
        xaxis_title=spec.x,
        yaxis_title=words.say("axes.median", y=spec.y),
        xaxis_type="category",
    )


@_register("strip")
def _strip(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    data, order = _by_group(spec, df)
    return px.strip(data, x=spec.x, y=_y(spec), category_orders=order)


@_register("histogram_overlay")
def _histogram_overlay(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    data = _data(spec, df)
    return px.histogram(
        data,
        x=_y(spec),
        color=_as_labels(data[spec.x]),
        barmode="overlay",
        opacity=0.6,
        category_orders={"color": _order(spec, "x", data[spec.x])},
    ).update_layout(legend_title=spec.x, yaxis_title=words.say("axes.count"))


@_register("density_by_group")
def _density_by_group(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    data = _data(spec, df)
    y = _y(spec)
    grid = np.linspace(data[y].min(), data[y].max(), 200)
    figure = go.Figure()
    labels = _as_labels(data[spec.x])
    for value in _order(spec, "x", data[spec.x]):
        sample = data.loc[labels == value, y].to_numpy(dtype=float)
        density = _gaussian_kde(sample, grid)
        if density is not None:
            figure.add_trace(
                go.Scatter(x=grid, y=density, mode="lines", name=str(value))
            )
    return figure.update_layout(
        xaxis_title=y, yaxis_title=words.say("axes.density"), legend_title=spec.x
    )


def _gaussian_kde(sample: np.ndarray, grid: np.ndarray) -> np.ndarray | None:
    """Gaussian kernel density estimate (Scott's rule), without scipy.

    Each observation contributes a small bell curve; the density is their
    average. Returns ``None`` when the sample is too small or constant.
    """
    if len(sample) < 2 or np.std(sample) == 0:
        return None
    bandwidth = np.std(sample, ddof=1) * len(sample) ** (-1 / 5)
    z = (grid[:, None] - sample[None, :]) / bandwidth
    result: np.ndarray = np.exp(-0.5 * z**2).mean(axis=1) / (
        bandwidth * np.sqrt(2 * np.pi)
    )
    return result


# ---------------------------------------------------------------------------
# Numeric x numeric: relationship
# ---------------------------------------------------------------------------


@_register("scatter")
def _scatter(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    return px.scatter(_data(spec, df), x=spec.x, y=_y(spec))


@_register("density_heatmap")
def _density_heatmap(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    return px.density_heatmap(
        _data(spec, df), x=spec.x, y=_y(spec), nbinsx=30, nbinsy=30
    ).update_coloraxes(colorbar_title_text=words.say("axes.count"))


@_register("scatter_trend")
def _scatter_trend(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    data = _data(spec, df)
    y = _y(spec)
    figure = px.scatter(data, x=spec.x, y=y, opacity=0.6)
    if data[spec.x].nunique() >= 2:
        slope, intercept = np.polyfit(data[spec.x], data[y], deg=1)  # least squares
        line_x = np.array([data[spec.x].min(), data[spec.x].max()])
        figure.add_trace(
            go.Scatter(
                x=line_x,
                y=slope * line_x + intercept,
                mode="lines",
                name=words.say("axes.trend"),
            )
        )
    return figure


# ---------------------------------------------------------------------------
# Category x category: compare and composition
# ---------------------------------------------------------------------------


def _counts(
    spec: ChartSpec, df: pd.DataFrame
) -> tuple[pd.DataFrame, dict[str, list[str]]]:
    """Number of rows for each (x, y) pair, as a long table, and label orders."""
    data = _data(spec, df)
    y = _y(spec)
    orders = {spec.x: _order(spec, "x", data[spec.x]), y: _order(spec, "y", data[y])}
    counts = data.groupby([spec.x, y]).size().reset_index(name="count")
    counts[spec.x] = _as_labels(counts[spec.x])
    counts[y] = _as_labels(counts[y])
    return counts, orders


@_register("grouped_bar")
def _grouped_bar(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    counts, orders = _counts(spec, df)
    return px.bar(
        counts,
        x=spec.x,
        y="count",
        color=_y(spec),
        barmode="group",
        category_orders=orders,
        labels=_counted(words),
    )


@_register("stacked_bar_100")
def _stacked_bar_100(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    counts, orders = _counts(spec, df)
    counts["percent"] = (
        100 * counts["count"] / counts.groupby(spec.x)["count"].transform("sum")
    )
    return px.bar(
        counts,
        x=spec.x,
        y="percent",
        color=_y(spec),
        barmode="stack",
        category_orders=orders,
        labels={"percent": words.say("axes.group_percent")},
    )


@_register("count_heatmap")
def _count_heatmap(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    data = _data(spec, df)
    table = pd.crosstab(_as_labels(data[_y(spec)]), _as_labels(data[spec.x]))
    table = table.reindex(
        index=_order(spec, "y", data[_y(spec)]),
        columns=_order(spec, "x", data[spec.x]),
    )
    return go.Figure(
        go.Heatmap(
            z=table.to_numpy(),
            x=list(table.columns),
            y=list(table.index),
            text=table.to_numpy(),
            texttemplate="%{text}",
        )
    ).update_layout(xaxis_title=spec.x, yaxis_title=spec.y)


# ---------------------------------------------------------------------------
# Date x numeric: trend
# ---------------------------------------------------------------------------


def _daily(spec: ChartSpec, df: pd.DataFrame) -> pd.DataFrame:
    """Mean of y for each date (groupby sorts the dates)."""
    data = _data(spec, df)
    return data.groupby(spec.x)[_y(spec)].mean().reset_index()


@_register("line")
def _line(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    return px.line(_daily(spec, df), x=spec.x, y=_y(spec))


@_register("line_rolling")
def _line_rolling(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    data = _daily(spec, df)
    y = _y(spec)
    figure = px.line(data, x=spec.x, y=y)
    rolling = data[y].rolling(window=7, min_periods=1).mean()
    figure.add_trace(
        go.Scatter(
            x=data[spec.x], y=rolling, mode="lines", name=words.say("axes.rolling")
        )
    )
    return figure


@_register("area")
def _area(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    return px.area(_daily(spec, df), x=spec.x, y=_y(spec))


# ---------------------------------------------------------------------------
# Date x category: composition
# ---------------------------------------------------------------------------


def _counts_by_period(
    spec: ChartSpec, df: pd.DataFrame
) -> tuple[pd.DataFrame, dict[str, list[str]]]:
    data = _data(spec, df)
    y = _y(spec)
    periods = data.assign(period=_period(data[spec.x]))
    counts = periods.groupby(["period", y]).size().reset_index(name="count")
    counts[y] = _as_labels(counts[y])
    return counts, {y: _order(spec, "y", data[y])}


@_register("stacked_area_100")
def _stacked_area_100(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    counts, orders = _counts_by_period(spec, df)
    return px.area(
        counts,
        x="period",
        y="count",
        color=_y(spec),
        groupnorm="percent",
        category_orders=orders,
        labels={"count": words.say("axes.period_percent")},
    ).update_xaxes(title=spec.x)


@_register("stacked_bar_period")
def _stacked_bar_period(
    spec: ChartSpec, df: pd.DataFrame, words: Messages
) -> go.Figure:
    counts, orders = _counts_by_period(spec, df)
    return px.bar(
        counts,
        x="period",
        y="count",
        color=_y(spec),
        barmode="stack",
        category_orders=orders,
        labels=_counted(words),
    ).update_xaxes(title=spec.x)


# ---------------------------------------------------------------------------
# Numeric x boolean: compare
# ---------------------------------------------------------------------------


@_register("box_by_class")
def _box_by_class(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    data = _data(spec, df)
    return px.box(data, x=spec.x, y=_as_labels(data[_y(spec)])).update_yaxes(
        title=spec.y
    )


@_register("histogram_by_class")
def _histogram_by_class(
    spec: ChartSpec, df: pd.DataFrame, words: Messages
) -> go.Figure:
    data = _data(spec, df)
    return px.histogram(
        data, x=spec.x, color=_as_labels(data[_y(spec)]), barmode="overlay", opacity=0.6
    ).update_layout(legend_title=spec.y, yaxis_title=words.say("axes.count"))


@_register("rate_by_bin")
def _rate_by_bin(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    data = _data(spec, df)
    y = _y(spec)
    bins = pd.qcut(data[spec.x], q=5, duplicates="drop")
    rate = data[y].astype(float).groupby(bins, observed=True).mean() * 100
    return go.Figure(
        go.Bar(x=[str(interval) for interval in rate.index], y=rate)
    ).update_layout(
        xaxis_title=words.say("axes.bins", x=spec.x),
        yaxis_title=words.say("axes.rate", y=spec.y),
        yaxis_range=[0, 100],
    )


# ---------------------------------------------------------------------------
# Category x binary target: rate by group (rank() only)
# ---------------------------------------------------------------------------


@_register("bar_rate")
def _bar_rate(spec: ChartSpec, df: pd.DataFrame, words: Messages) -> go.Figure:
    """Share of the positive class in each group, from 0 to 100 %, with sizes."""
    data = _data(spec, df)
    y = _y(spec)
    positive = positive_class(data[y])
    order = _order(spec, "x", data[spec.x])
    hits = (data[y] == positive).groupby(_as_labels(data[spec.x]))
    rate = hits.mean().reindex(order) * 100
    sizes = hits.size().reindex(order)
    return go.Figure(
        go.Bar(
            x=order,
            y=rate,
            text=[f"n={size}" for size in sizes],
            textposition="outside",
            cliponaxis=False,
        )
    ).update_layout(
        xaxis={"title": spec.x, "type": "category"},
        yaxis_title=words.say("axes.rate_of", y=y, positive=positive),
        yaxis_range=[0, 100],
    )
