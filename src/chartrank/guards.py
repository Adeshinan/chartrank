"""Guard rules: no misleading or unreadable chart (EF-30 to EF-35).

Each rule is a small function that receives the candidate charts of ONE intent
(``ChartSpec``, best first) and a ``Context`` (the data and its profile), and
returns the charts, possibly changed: a chart removed, moved to the front, or
given a transform (log scale, top 10...), a note shown under it, or a caution
for the "avoid if" explanation.

The rules run in a fixed order, ``RULES``:

1. ``forbidden``: never a 3D chart, a double axis or a donut over 5 slices;
2. ``top_n``: more than 10 categories -> the top 10 + "Other";
3. ``natural_order``: categories in their natural order (declared order,
   days, months, numbers), otherwise by frequency;
4. ``skewed_log``: very skewed positive values -> log scale, box first;
5. ``overplotting``: more than 5,000 points -> 2D histogram first;
6. ``small_n``: fewer than 30 rows -> every point (strip) first;
7. ``imbalanced``: a group under 5 % of the rows -> caution, counts shown;
8. ``missing_note``: rows left out because of missing values are counted.

The rules that move a chart to the front come late, the most specific last:
with only 20 rows, the strip plot (small_n) wins over the box (skewed_log).
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from chartrank._messages import Messages
from chartrank.profile import Profile
from chartrank.spec import ChartSpec

#: Thresholds of the guard rules (section 6.3 of the specification).
GUARD_THRESHOLDS: dict[str, float] = {
    # skewed_log: skewness above this...
    "skew_log": 2.0,
    # ...and at most this share of zeros (a log scale cannot show 0)
    "log_max_zero_share": 0.05,
    # top_n: categories kept before "Other"
    "top_n": 10,
    # overplotting: points above which a scatter becomes unreadable
    "overplotting": 5000,
    # small_n: rows under which every point is shown
    "small_n": 30,
    # imbalanced: a group holding less than this share of the rows
    "imbalanced": 0.05,
    # forbidden: a donut never has more slices than this
    "donut_max_slices": 5,
}

#: Chart kinds that are never proposed (section 6.4): they mislead the eye.
FORBIDDEN_KINDS = frozenset({"pie3d", "bar3d", "scatter3d", "surface3d", "dual_axis"})

#: Where a numeric column is drawn on a continuous axis, per chart kind:
#: role in the spec ("x" or "y") -> axis of the figure. Bars are absent on
#: purpose: a bar must start at zero, so it never gets a log scale.
LOG_AXES: dict[str, dict[str, str]] = {
    "box": {"y": "y"},
    "violin": {"y": "y"},
    "strip": {"y": "y"},
    "box_single": {"x": "y"},
    "violin_single": {"x": "y"},
    "ecdf": {"x": "x"},
    "scatter": {"x": "x", "y": "y"},
    "scatter_trend": {"x": "x", "y": "y"},
    "box_by_class": {"x": "x"},
}

#: Charts that draw one shape per group of x, and can show each group's size.
_GROUP_SHAPES = ("box", "violin", "strip", "bar_median")
#: (``bar_rate`` writes the size of each group on its bar.)
_GROUP_CHARTS = (*_GROUP_SHAPES, "density_by_group", "histogram_overlay", "bar_rate")

_DAYS = [
    ("monday", "mon", "lundi", "lun"),
    ("tuesday", "tue", "tues", "mardi", "mar"),
    ("wednesday", "wed", "mercredi", "mer"),
    ("thursday", "thu", "thur", "thurs", "jeudi", "jeu"),
    ("friday", "fri", "vendredi", "ven"),
    ("saturday", "sat", "samedi", "sam"),
    ("sunday", "sun", "dimanche", "dim"),
]
_MONTHS = [
    ("january", "jan", "janvier", "janv"),
    ("february", "feb", "février", "fevrier", "févr", "fevr", "fév"),
    ("march", "mars"),
    ("april", "apr", "avril", "avr"),
    ("may", "mai"),
    ("june", "jun", "juin"),
    ("july", "jul", "juillet", "juil"),
    ("august", "aug", "août", "aout"),
    ("september", "sep", "sept", "septembre"),
    ("october", "oct", "octobre"),
    ("november", "nov", "novembre"),
    ("december", "dec", "décembre", "decembre", "déc"),
]
#: Word -> position in its calendar (days and months, English and French).
_CALENDARS = [
    {word: i for i, words in enumerate(table) for word in words}
    for table in (_DAYS, _MONTHS)
]


@dataclass(frozen=True)
class Context:
    """What the rules know about the data.

    Attributes:
        data: The column(s) of the charts, as ChartRank reads them.
        profile: Their profile (types, skewness, dictionary...).
        plot_types: Column -> plot type ("numeric", "category"...).
        thresholds: Thresholds of the rules (``GUARD_THRESHOLDS``).
        words: Language of the notes and cautions.
    """

    data: pd.DataFrame
    profile: Profile
    plot_types: Mapping[str, str]
    thresholds: Mapping[str, float] = field(default_factory=lambda: GUARD_THRESHOLDS)
    words: Messages = field(default_factory=Messages)

    def complete(self, spec: ChartSpec) -> pd.DataFrame:
        """Rows where every column of the chart has a value."""
        return self.data[_columns(spec)].dropna()


Rule = Callable[[list[ChartSpec], Context], list[ChartSpec]]


def apply_guards(specs: list[ChartSpec], context: Context) -> list[ChartSpec]:
    """Run every rule of ``RULES``, in order, on the charts of one intent."""
    for rule in RULES:
        specs = rule(specs, context)
    return specs


# ---------------------------------------------------------------------------
# The rules
# ---------------------------------------------------------------------------


def forbidden(specs: list[ChartSpec], context: Context) -> list[ChartSpec]:
    """Remove charts that mislead: 3D, double axis, donut over 5 slices (EF-35)."""
    max_slices = context.thresholds["donut_max_slices"]
    return [
        spec
        for spec in specs
        if spec.kind not in FORBIDDEN_KINDS
        and not (spec.kind == "donut" and _distinct(context, spec.x) > max_slices)
    ]


def top_n(specs: list[ChartSpec], context: Context) -> list[ChartSpec]:
    """Keep the 10 most frequent categories, the others become "Other" (EF-31)."""
    n = int(context.thresholds["top_n"])
    result = []
    for spec in specs:
        for role, column in _roles(spec):
            distinct = _distinct(context, column)
            if context.plot_types.get(column) == "category" and distinct > n:
                spec = spec.add_transform(("top_n", role, n)).add_note(
                    context.words.say(
                        "notes.top_n",
                        n,
                        distinct=context.words.count(distinct),
                        others=context.words.count(distinct - n),
                        column=column,
                    )
                )
        result.append(spec)
    return result


def natural_order(specs: list[ChartSpec], context: Context) -> list[ChartSpec]:
    """Put categories in their natural order, otherwise by frequency (EF-33).

    Natural order, by priority: the ``order`` of the data dictionary, then
    days and months (English or French), then numbers (1 < 2 < 10, the
    renderer's default). Other labels are sorted by frequency, the most
    frequent first.
    """
    result = []
    for spec in specs:
        for role, column in _roles(spec):
            if context.plot_types.get(column) not in ("category", "boolean"):
                continue
            order = _order_of(spec, role, column, context)
            if order:
                spec = spec.add_transform(("order", role, order))
        result.append(spec)
    return result


def skewed_log(specs: list[ChartSpec], context: Context) -> list[ChartSpec]:
    """Very skewed positive values: log scale, and the box first in compare (EF-30).

    A log scale needs values above zero; a few zeros (at most 5 %) are
    accepted and counted in a note, because they cannot be drawn.
    """
    result = []
    for spec in specs:
        for role, axis in LOG_AXES.get(spec.kind, {}).items():
            column = getattr(spec, role)
            reason = _skew_reason(column, context)
            if reason:
                spec = spec.add_transform(("log", axis))
                for note in reason:
                    spec = spec.add_note(note)
        result.append(spec)
    if any(spec.get("log") for spec in result) and _intent(result) == "compare":
        result = _to_front(result, "box")
    return result


def overplotting(specs: list[ChartSpec], context: Context) -> list[ChartSpec]:
    """Over 5,000 points: the 2D histogram first, transparent scatters (EF-32)."""
    if not specs or specs[0].y is None:
        return specs
    n = len(context.complete(specs[0]))
    if n <= context.thresholds["overplotting"]:
        return specs
    result = []
    for spec in specs:
        if spec.kind in ("scatter", "scatter_trend"):
            spec = spec.add_transform(("opacity", 0.3)).add_note(
                context.words.say("notes.opacity", n)
            )
        elif spec.kind == "density_heatmap":
            spec = spec.add_note(context.words.say("notes.squares", n))
        result.append(spec)
    return _to_front(result, "density_heatmap")


def small_n(specs: list[ChartSpec], context: Context) -> list[ChartSpec]:
    """Under 30 rows: every point (strip plot) before boxes and violins."""
    if not specs or not any(spec.kind == "strip" for spec in specs):
        return specs
    n = len(context.complete(specs[0]))
    if n >= context.thresholds["small_n"]:
        return specs
    result = [
        spec.add_note(context.words.say("notes.small_n", n))
        if spec.kind == "strip"
        else spec
        for spec in specs
    ]
    return _to_front(result, "strip")


def imbalanced(specs: list[ChartSpec], context: Context) -> list[ChartSpec]:
    """A group under 5 % of the rows: a caution, and each group's size shown."""
    result = []
    for spec in specs:
        if spec.kind in _GROUP_CHARTS and spec.y is not None:
            counts = drawn_groups(spec, context.complete(spec)).value_counts()
            total = counts.sum()
            small = [
                (group, int(count))
                for group, count in counts.items()
                if count / total < context.thresholds["imbalanced"]
            ]
            if small:
                spec = spec.add_caution(
                    _imbalance_caution(spec.x, small, total, context)
                )
            if small and spec.kind in _GROUP_SHAPES:
                spec = spec.add_transform(("counts", "x"))
        result.append(spec)
    return result


def missing_note(specs: list[ChartSpec], context: Context) -> list[ChartSpec]:
    """Count the rows left out because of missing values (EF-34)."""
    if not specs:
        return specs
    columns = _columns(specs[0])
    rows = context.data[columns]
    left_out = int(rows.isna().any(axis=1).sum())
    if not left_out:
        return specs
    words = context.words
    missing = {c: int(rows[c].isna().sum()) for c in columns if rows[c].isna().any()}
    if len(missing) == 1:
        note = words.say("notes.missing", left_out, column=next(iter(missing)))
    else:
        detail = ", ".join(
            words.say("notes.missing_detail", count=words.count(n), column=c)
            for c, n in missing.items()
        )
        note = words.say("notes.missing_both", left_out, detail=detail)
    return [spec.add_note(note) for spec in specs]


#: The rules, in the order they run (see the module docstring).
RULES: tuple[Rule, ...] = (
    forbidden,
    top_n,
    natural_order,
    skewed_log,
    overplotting,
    small_n,
    imbalanced,
    missing_note,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _columns(spec: ChartSpec) -> list[str]:
    return [spec.x] if spec.y is None else [spec.x, spec.y]


def _roles(spec: ChartSpec) -> list[tuple[str, str]]:
    """(role, column) pairs: ("x", "Pclass"), ("y", "Fare")."""
    roles = [("x", spec.x)]
    if spec.y is not None:
        roles.append(("y", spec.y))
    return roles


def _distinct(context: Context, column: str) -> int:
    return int(context.data[column].nunique())


def _intent(specs: list[ChartSpec]) -> str:
    return specs[0].intent if specs else ""


def _to_front(specs: list[ChartSpec], kind: str) -> list[ChartSpec]:
    """Move the chart of this kind (if any) to the front: it becomes ★."""
    chosen = [spec for spec in specs if spec.kind == kind]
    return chosen + [spec for spec in specs if spec.kind != kind]


def _skew_reason(column: str | None, context: Context) -> list[str]:
    """Notes explaining the log scale of ``column``, or [] if not needed."""
    if column is None or context.plot_types.get(column) != "numeric":
        return []
    skew = context.profile[column].skew
    values = context.data[column].dropna()
    if not skew > context.thresholds["skew_log"] or (values < 0).any():
        return []
    zeros = int((values == 0).sum())
    if zeros > context.thresholds["log_max_zero_share"] * len(values):
        return []
    words = context.words
    notes = [words.say("notes.log", column=column, skew=words.decimal(skew, 1))]
    if zeros:
        notes.append(words.say("notes.log_zeros", zeros, column=column))
    return notes


def _order_of(
    spec: ChartSpec, role: str, column: str, context: Context
) -> tuple[str, ...]:
    """Natural order of the labels of ``column``, or () for the default."""
    values = context.data[column].dropna()
    declared = context.profile.dictionary[column].order
    if declared:
        return tuple(str(value) for value in declared)
    calendar = _calendar_order(values)
    if calendar:
        return calendar
    if pd.api.types.is_numeric_dtype(values) or pd.api.types.is_bool_dtype(values):
        return ()  # numbers: the renderer sorts them (1 < 2 < 10)
    labels = values.astype(str)
    kept = spec.get("top_n")
    order = list(labels.value_counts().index)
    if kept and any(args[0] == role for args in kept):
        order = order[: int(kept[0][1])] + ["Other"]
    return tuple(order)


def drawn_groups(
    spec: ChartSpec, rows: pd.DataFrame, role: str = "x"
) -> "pd.Series[Any]":
    """The categories as drawn: with ``top_n``, the top labels and "Other"."""
    groups: pd.Series[Any] = rows[getattr(spec, role)]
    for limited, n in spec.get("top_n"):
        if limited == role:
            labels = groups.astype(str)
            kept = labels.value_counts().index[:n]
            groups = labels.where(labels.isin(kept), "Other")
    return groups


def _imbalance_caution(
    column: str, small: list[tuple[Any, int]], total: int, context: Context
) -> str:
    """One sentence for the small groups, the 3 smallest named."""
    words = context.words
    label = context.profile.dictionary[column].label_of
    if len(small) == 1:
        group, count = small[0]
        return words.say(
            "cautions.small_group",
            group=label(group),
            column=column,
            share=words.share(count / total),
            count=words.count(count),
        )
    smallest = sorted(small, key=lambda item: item[1])[:3]
    named = ", ".join(
        words.say("cautions.named_group", group=label(g), share=words.share(c / total))
        for g, c in smallest
    )
    limit = context.thresholds["imbalanced"]
    return words.say(
        "cautions.small_groups",
        groups=len(small),
        column=column,
        limit=words.number(100 * limit, "%"),
        named=named,
    )


def _word(label: str) -> str:
    """ "Mon." -> "mon": the label as it is looked up in the calendars."""
    return label.strip().lower().rstrip(".")


def _calendar_order(values: "pd.Series[Any]") -> tuple[str, ...]:
    """Days or months in calendar order, or () if the labels are not dates."""
    labels = sorted({str(value) for value in values})
    for calendar in _CALENDARS:
        positions = [calendar.get(_word(label)) for label in labels]
        if labels and all(p is not None for p in positions):
            pairs = sorted(zip(positions, labels, strict=True))
            return tuple(label for _, label in pairs)
    return ()
