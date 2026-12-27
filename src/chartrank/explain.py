"""Explanations with the user's own numbers (EF-40 to EF-44).

``why()`` writes the text of ``chart.why`` in three steps:

1. compute the *facts* of the chart from its data (median of each group,
   correlation, most frequent value...), one small function per family;
2. fill the "good for" and "avoid if" templates of the chart kind with them;
3. add what is specific to these data: a misleading mean, small groups.

``explain()`` says why the ★ comes before the next chart.
"""

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd

from chartrank._messages import Messages
from chartrank.guards import GUARD_THRESHOLDS, drawn_groups
from chartrank.profile import Profile
from chartrank.spec import ChartSpec
from chartrank.target import positive_class

if TYPE_CHECKING:  # gallery.py imports this module
    from chartrank.gallery import Gallery


def explain(gallery: "Gallery") -> str:
    """Say why the recommended chart (★) comes first.

    Args:
        gallery: What ``suggest()`` returned. The text is in its language.

    Returns:
        One or two sentences with the numbers of the data.

    Example:
        >>> import pandas as pd
        >>> from chartrank import suggest
        >>> df = pd.DataFrame({"Pclass": [1, 2, 3, 3], "Fare": [80.0, 21.5, 7.9, 8.1]})
        >>> print(explain(suggest(df, "Pclass", "Fare", "compare")))
        ★ Strip plot rather than box plot: with only 4 rows, showing every point is more honest than summing them up.
    """  # noqa: E501
    best = gallery.best
    other = gallery[1].spec if len(gallery) > 1 else None
    return best_reason(best.spec, other, best.profile, Messages(gallery.lang))


def why(spec: ChartSpec, columns: Profile, words: Messages) -> str:
    """The text of ``chart.why``: good for, avoid if, and what to watch."""
    facts = _facts(spec, columns, words)
    if facts is None:
        return words.say("why.no_rows")
    good = words.say(f"good_for.{spec.kind}", **facts)
    avoid = words.say(f"avoid_if.{spec.kind}", **facts)
    lines = [words.say("why.good", text=good)]
    if _mean_misleads(spec, columns):
        lines.append(words.say("why.mean_misleads", **facts))
    lines.append(words.say("why.avoid", text=avoid))
    lines += [words.say("why.careful", text=caution) for caution in spec.cautions]
    return "\n".join(lines)


def best_reason(
    best: ChartSpec, other: ChartSpec | None, columns: Profile, words: Messages
) -> str:
    """Why ``best`` is the ★, compared with the next chart."""
    facts = _facts(best, columns, words)
    if facts is None:
        return words.say("why.no_rows")
    key = f"star.{best.kind}"
    if best.kind == "box" and _mean_misleads(best, columns):
        key = "star.box_skewed"
    reason = words.say(key, **facts)
    name = words.say(f"kinds.{best.kind}")
    name = name[0].upper() + name[1:]
    if other is None:
        return words.say("explain.star_alone", best=name, reason=reason)
    return words.say(
        "explain.star",
        best=name,
        other=words.say(f"kinds.{other.kind}"),
        reason=reason,
    )


# ---------------------------------------------------------------------------
# Facts: the numbers that fill the templates
# ---------------------------------------------------------------------------


class _Data:
    """The complete rows of a chart, and how to write its values."""

    def __init__(self, spec: ChartSpec, columns: Profile, words: Messages) -> None:
        self.spec, self.columns, self.words = spec, columns, words
        names = [spec.x] if spec.y is None else [spec.x, spec.y]
        self.rows = columns.data[names].dropna()

    def name(self, column: str) -> str:
        """The description of the dictionary, or the column name."""
        return self.columns.dictionary[column].description or column

    def value(self, column: str, value: Any) -> str:
        """A number of this column, with its unit."""
        return self.words.number(float(value), self.columns.dictionary[column].unit)

    def label(self, column: str, value: Any) -> str:
        """A category: its label in the dictionary, or the value itself."""
        return self.columns.dictionary[column].label_of(value)

    def groups(self, role: str) -> "pd.Series[Any]":
        """The categories of a column, as drawn (top 10 + "Other")."""
        return drawn_groups(self.spec, self.rows, role)


def _facts(
    spec: ChartSpec, columns: Profile, words: Messages
) -> dict[str, object] | None:
    """The values of the templates of a chart, or None without any row."""
    data = _Data(spec, columns, words)
    if data.rows.empty:
        return None
    facts: dict[str, object] = {
        "x": data.name(spec.x),
        "y": "" if spec.y is None else data.name(spec.y),
        "n": words.count(len(data.rows)),
    }
    return facts | _FACTS[spec.kind](data)


def _one_number(data: _Data) -> dict[str, object]:
    x = data.spec.x
    values = data.rows[x].astype(float)
    return {
        "min": data.value(x, values.min()),
        "max": data.value(x, values.max()),
        "q1": data.value(x, values.quantile(0.25)),
        "q3": data.value(x, values.quantile(0.75)),
        "p90": data.value(x, values.quantile(0.9)),
        **_center(data, x),
    }


def _one_category(data: _Data) -> dict[str, object]:
    return _most_frequent(data, data.spec.x)


def _one_date(data: _Data) -> dict[str, object]:
    return _period(data)


def _numbers_by_x(data: _Data) -> dict[str, object]:
    """Numbers of y in the groups of x (box, violin, strip...)."""
    return _by_group(data, _column_y(data), data.spec.x, data.groups("x"))


def _numbers_by_y(data: _Data) -> dict[str, object]:
    """Numbers of x in the classes of y (box by class...)."""
    y = _column_y(data)
    return _by_group(data, data.spec.x, y, data.rows[y])


def _two_numbers(data: _Data) -> dict[str, object]:
    # Spearman = Pearson on the ranks: any steadily rising or falling link
    # counts, not only straight lines, and extreme values weigh little.
    ranks = data.rows.astype(float).rank()
    if (ranks.nunique() < 2).any():
        return {"rho": data.words.decimal(np.nan, 2)}  # a constant: undefined
    rho = ranks[data.spec.x].corr(ranks[_column_y(data)])
    return {"rho": data.words.decimal(float(rho), 2)}


def _two_categories(data: _Data) -> dict[str, object]:
    x, y = data.spec.x, _column_y(data)
    table = pd.crosstab(data.groups("x"), data.groups("y"))
    row, col = divmod(int(np.argmax(table.to_numpy())), table.shape[1])
    overall = table.sum().idxmax()
    shares = table[overall] / table.sum(axis=1)
    return {
        "k": data.words.count(len(table)),
        "top_x": data.label(x, table.index[row]),
        "top_y": data.label(y, table.columns[col]),
        "top_count": data.words.count(int(table.to_numpy().max())),
        "top_y_overall": data.label(y, overall),
        "low_share": data.words.share(float(shares.min())),
        "high_share": data.words.share(float(shares.max())),
    }


def _number_over_time(data: _Data) -> dict[str, object]:
    y = _column_y(data)
    # the charts draw the mean of y at each date
    drawn = data.rows.groupby(data.spec.x)[y].mean()
    return _period(data) | {
        "low": data.value(y, drawn.min()),
        "high": data.value(y, drawn.max()),
    }


def _category_over_time(data: _Data) -> dict[str, object]:
    y = _column_y(data)
    return _period(data) | _most_frequent(data, y, data.groups("y"))


def _rate(data: _Data) -> dict[str, object]:
    # the same 5 bins as the renderer
    bins = pd.qcut(data.rows[data.spec.x], q=5, duplicates="drop")
    rates = data.rows[_column_y(data)].astype(float).groupby(bins, observed=True).mean()
    return {
        "low_rate": data.words.share(float(rates.min())),
        "high_rate": data.words.share(float(rates.max())),
        "bins": data.words.count(len(rates)),
    }


def _rate_by_group(data: _Data) -> dict[str, object]:
    """Share of the positive class of y in each group of x (bar_rate)."""
    y = _column_y(data)
    positive = positive_class(data.rows[y])
    rates = (data.rows[y] == positive).groupby(data.groups("x")).mean()
    return {
        "k": data.words.count(len(rates)),
        "positive": data.label(y, positive),
        "low_rate": data.words.share(float(rates.min())),
        "low_group": data.label(data.spec.x, rates.idxmin()),
        "high_rate": data.words.share(float(rates.max())),
        "high_group": data.label(data.spec.x, rates.idxmax()),
    }


def _center(data: _Data, column: str) -> dict[str, object]:
    """Median and mean of a numeric column."""
    values = data.rows[column].astype(float)
    return {
        "column": data.name(column),
        "median": data.value(column, values.median()),
        "mean": data.value(column, values.mean()),
    }


def _by_group(
    data: _Data, column: str, by: str, groups: "pd.Series[Any]"
) -> dict[str, object]:
    """Medians and sizes of the groups, and the center of the whole column."""
    grouped = data.rows[column].astype(float).groupby(groups)
    medians, sizes = grouped.median(), grouped.size()
    return {
        "k": data.words.count(len(sizes)),
        "low": data.value(column, medians.min()),
        "low_group": data.label(by, medians.idxmin()),
        "high": data.value(column, medians.max()),
        "high_group": data.label(by, medians.idxmax()),
        "smallest": data.words.count(int(sizes.min())),
        "smallest_group": data.label(by, sizes.idxmin()),
        "largest": data.words.count(int(sizes.max())),
        **_center(data, column),
    }


def _most_frequent(
    data: _Data, column: str, groups: "pd.Series[Any] | None" = None
) -> dict[str, object]:
    """Number of values, and the most frequent one with its share."""
    counts = (data.rows[column] if groups is None else groups).value_counts()
    return {
        "k": data.words.count(len(counts)),
        "top": data.label(column, counts.index[0]),
        "top_share": data.words.share(float(counts.iloc[0] / counts.sum())),
    }


def _period(data: _Data) -> dict[str, object]:
    dates = data.rows[data.spec.x]
    return {"start": data.words.day(dates.min()), "end": data.words.day(dates.max())}


def _column_y(data: _Data) -> str:
    assert data.spec.y is not None  # every two-variable kind has a y column
    return data.spec.y


_NUMBER_KINDS = ("histogram", "box_single", "violin_single", "density", "ecdf")
_BY_X_KINDS = (
    "box",
    "violin",
    "bar_median",
    "strip",
    "density_by_group",
    "histogram_overlay",
)
_BY_Y_KINDS = ("box_by_class", "histogram_by_class")

#: Family of facts of each chart kind.
_FACTS: dict[str, Callable[[_Data], dict[str, object]]] = {
    kind: function
    for kinds, function in (
        (_NUMBER_KINDS, _one_number),
        (("bar_sorted", "bar_100", "donut", "bar_top", "treemap"), _one_category),
        (("bar_ordered", "bar_cumulative"), _one_category),
        (("count_line", "count_bar_period"), _one_date),
        (_BY_X_KINDS, _numbers_by_x),
        (_BY_Y_KINDS, _numbers_by_y),
        (("scatter", "density_heatmap", "scatter_trend"), _two_numbers),
        (("grouped_bar", "stacked_bar_100", "count_heatmap"), _two_categories),
        (("line", "line_rolling", "area"), _number_over_time),
        (("stacked_area_100", "stacked_bar_period"), _category_over_time),
        (("rate_by_bin",), _rate),
        (("bar_rate",), _rate_by_group),
    )
    for kind in kinds
}


def _mean_misleads(spec: ChartSpec, columns: Profile) -> bool:
    """True if the chart shows a very skewed column (same threshold as the log)."""
    if spec.kind in _NUMBER_KINDS or spec.kind in _BY_Y_KINDS:
        column = spec.x
    elif spec.kind in _BY_X_KINDS and spec.y is not None:
        column = spec.y
    else:
        return False
    return abs(columns[column].skew) > GUARD_THRESHOLDS["skew_log"]
