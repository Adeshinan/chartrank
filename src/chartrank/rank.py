"""``rank(df, target=)``: which columns to look at first (EF-60 to EF-68).

Every column is measured against the target with ``chartrank.target``
(Cramér's V, correlation ratio η or Spearman, all between 0 and 1), then the
columns are sorted from the strongest association to the weakest.

Columns that cannot be measured (identifiers, free text, constant...) are left
out and listed in ``warnings``, as are associations so strong (≥ 0.95) that
the column is probably computed from the target: a *data leak*.

Each ranked column also has its chart against the target (``r["Sex"]``): the
★ of the same recommender as ``suggest()``, with a ``.why`` that says, with
the numbers of the data, how the column goes with the target (EF-63, EF-64).

Without a target, ``rank(df)`` sorts the columns by *visual interest* (EF-67):
how much their distribution deserves a look (skewness, extreme values,
missing values, imbalance), each with its distribution chart.
"""

import html
import math
from collections.abc import Iterator
from functools import cached_property
from typing import Any

import pandas as pd

from chartrank._messages import Messages
from chartrank._validation import check_choice
from chartrank.catalog import plot_type
from chartrank.data import DataSource, load
from chartrank.dictionary import Dictionary, DictionarySource, load_dictionary
from chartrank.gallery import Chart, chart_cell, grid
from chartrank.guards import drawn_groups
from chartrank.profile import ColumnProfile, Profile, profile
from chartrank.recommend import recommend_with_profile
from chartrank.spec import ChartSpec
from chartrank.target import Association, measure, positive_class, task_of

#: From this strength on, a column is probably computed from the target.
LEAK_THRESHOLD = 0.95

#: Types never measured, and the key of their reason in the locales.
_EXCLUDED = {
    "id": "identifier",
    "text": "text",
    "empty": "empty",
    "constant": "constant",
}

#: Columns of ``Ranking.scores``.
SCORE_COLUMNS = ("variable", "measure", "strength", "n")

#: Columns of ``Ranking.scores`` without a target.
INTEREST_COLUMNS = ("variable", "score", "reason")

#: How the indicators of the profile become parts of the interest score, each
#: between 0 and 1 (the missing share is used as it is):
#:
#: - ``skew``: |skewness| at which the "skewed" part is full; 2, the
#:   threshold of the log scale, gives half of it;
#: - ``outliers``: share of extreme values (1.5 × IQR rule) at which the
#:   "extreme values" part is full;
#: - ``reason_min``: a part below this is too small to be given as a reason.
#:
#: The imbalance of a category is 0 when its values are equally frequent and
#: 1 when a single value holds every row.
INTEREST = {"skew": 4.0, "outliers": 0.20, "reason_min": 0.10}

#: Intents tried for the chart of a column alone, in this order.
_SINGLE_INTENTS = ("distribution", "composition", "trend")

#: Below this strength, ``.why`` only says that the association is very weak.
WEAK_ASSOCIATION = 0.05

#: Intents tried for the chart of a column, in this order, by kind of target:
#: classes are compared, a numeric target is related to the column.
_INTENTS = {
    "classes": ("compare", "composition", "trend", "relationship"),
    "regression": ("relationship", "compare", "trend", "composition"),
}


class RankedChart(Chart):
    """The ★ chart of one ranked column against the target.

    The same object as ``suggest(...).best`` (``.figure``, ``.notes``,
    ``.show()``...), with the association measured by ``rank()``. Its
    ``.why`` is one sentence with the numbers of the data, e.g. "Survived is
    1 for 74.2% of the rows where Sex is female, against 18.9% where it is
    male (Cramér's V 0.54)."
    """

    def __init__(
        self,
        spec: ChartSpec,
        columns: Profile,
        lang: str,
        *,
        column: str,
        target: str | None = None,
        task: str | None = None,
        association: Association | None = None,
        reason: str = "",
    ) -> None:
        super().__init__(spec, columns, lang)
        self.column = column
        #: The target, or None for ``rank(df)`` without a target.
        self.target = target
        self.task = task
        #: Measure, strength and rows used against the target (None without).
        self.association = association
        #: Without a target: why the column is worth a look.
        self.reason = reason

    @cached_property
    def why(self) -> str:
        """How the column goes with the target, in one sentence with numbers.

        Without a target: what makes the column worth a look.
        """
        words = Messages(self.lang)
        if self.association is None:
            return words.say(
                "rank.why_interest", column=self.column, reasons=self.reason
            )
        return _sentence(self, self.association, words)


class Ranking:
    """What ``rank()`` returns: the columns sorted by association with the target.

    Attributes:
        target: The target column, or None (ranking by visual interest).
        task: ``"binary"``, ``"multiclass"`` or ``"regression"`` (None
            without a target).
        scores: DataFrame with one row per measured column, strongest first:
            ``variable``, ``measure`` (``cramers_v``, ``eta``, ``spearman``),
            ``strength`` (0 to 1) and ``n`` (rows used). Without a target:
            ``variable``, ``score`` (0 to 1) and ``reason``.
        warnings: Columns left out, and probable data leaks.
        note: Reminder that an association is not an importance in a model.
        profile: Profile of the data, as ChartRank reads it.
    """

    def __init__(
        self,
        target: str | None,
        task: str | None,
        scores: pd.DataFrame,
        warnings: list[str],
        note: str,
        columns: Profile,
        lang: str = "en",
    ) -> None:
        self.target = target
        self.task = task
        self.scores = scores
        self.warnings = warnings
        self.note = note
        self.profile = columns
        self.lang = lang

        self._charts: dict[str, RankedChart] = {}

    def __len__(self) -> int:
        return len(self.scores)

    def __getitem__(self, key: int | str) -> RankedChart:
        """The chart of a ranked column: ``r[0]`` (the first) or ``r["Sex"]``.

        The chart is drawn once, then the same object is returned.
        """
        if isinstance(key, str):
            name = self._ranked(key)
        else:
            name = str(self.scores["variable"].iloc[key])
        if name not in self._charts:
            self._charts[name] = self._chart(name)
        return self._charts[name]

    def __iter__(self) -> Iterator[RankedChart]:
        for i in range(len(self)):
            yield self[i]

    def show(self, top: int | None = 5) -> None:
        """Display the charts of the ``top`` first columns, with their sentence.

        ``top=None`` shows every ranked column. In a notebook the charts form
        a grid; elsewhere each sentence is printed and each chart opens in
        the browser.
        """
        if top is not None and top < 1:
            raise ValueError(f"top must be 1 or more, got {top}. Or leave it out.")
        charts = list(self)[:top]
        try:
            from IPython.display import HTML, display
        except ImportError:
            for chart in charts:
                print(chart.why)
                chart.show()
            return
        # IPython's display functions have no type annotations
        display(HTML(self._charts_html(charts)))  # type: ignore[no-untyped-call]

    def _charts_html(self, charts: list[RankedChart]) -> str:
        """The grid of ``show()``: one cell per column, in the ranking order."""
        words = Messages(self.lang)
        cells = [
            chart_cell(
                chart,
                f"[{i}] {chart.column} · {self._label(chart, words)}",
                [chart.why],
                i == 0,
                chart.notes,
            )
            for i, chart in enumerate(charts)
        ]
        note = html.escape(self.note)
        note = f'<div style="color:#555;margin-top:8px"><i>{note}</i></div>'
        return grid(cells) + note

    def _label(self, chart: RankedChart, words: Messages) -> str:
        """ "Cramér's V 0.54" against a target, "score 0.81" without."""
        if chart.association is not None:
            return _strength(chart.association, words)
        score = self.scores.loc[self.scores["variable"] == chart.column, "score"]
        return words.say("rank.score", value=words.decimal(float(score.iloc[0]), 2))

    def _ranked(self, name: str) -> str:
        """Check that ``name`` is a ranked column, with a clear error otherwise."""
        ranked = [str(variable) for variable in self.scores["variable"]]
        if name not in ranked and name in self.profile.data.columns:
            raise ValueError(
                f"Column '{name}' is not in the ranking (the target, or left out: "
                "see r.warnings, or the top= of rank()). "
                f"Ranked columns: {', '.join(ranked)}."
            )
        check_choice(name, ranked, "ranked column")
        return name

    def _chart(self, name: str) -> RankedChart:
        """The ★ of the recommender for ``name`` against the target.

        Against a binary target, a category gets the rate of the positive
        class in each of its groups (``bar_rate``) before the catalog's charts.
        """
        row = self.scores[self.scores["variable"] == name].iloc[0]
        if self.target is None:
            return self._single_chart(name, str(row["reason"]))
        association = Association(
            str(row["measure"]), float(row["strength"]), int(row["n"])
        )
        column = self.profile[name]
        first: tuple[str, ...] = ()
        if self.task == "binary" and plot_type(column.type, column.distinct) in (
            "category",
            "boolean",
        ):
            first = ("bar_rate",)
        kind = "regression" if self.task == "regression" else "classes"
        for intent in _INTENTS[kind]:
            try:
                specs, columns = recommend_with_profile(
                    self.profile.data,
                    name,
                    self.target,
                    intent,
                    function="rank",
                    dictionary=self.profile.dictionary,
                    lang=self.lang,
                    first=first if intent == "compare" else (),
                )
            except ValueError:  # no chart for this intent: try the next one
                continue
            return RankedChart(
                specs[0],
                columns,
                self.lang,
                column=name,
                target=self.target,
                task=self.task,
                association=association,
            )
        raise ValueError(  # pragma: no cover - every measured type can be drawn
            f"No chart for '{name}' against '{self.target}'."
        )

    def _single_chart(self, name: str, reason: str) -> RankedChart:
        """Without a target: the ★ distribution chart of the column alone."""
        for intent in _SINGLE_INTENTS:
            try:
                specs, columns = recommend_with_profile(
                    self.profile.data,
                    name,
                    None,
                    intent,
                    function="rank",
                    dictionary=self.profile.dictionary,
                    lang=self.lang,
                )
            except ValueError:  # no chart for this intent: try the next one
                continue
            return RankedChart(specs[0], columns, self.lang, column=name, reason=reason)
        raise ValueError(  # pragma: no cover - every ranked type can be drawn
            f"No chart for '{name}'."
        )

    def __repr__(self) -> str:
        if self.target is None:
            title = f"Ranking of {len(self)} columns by visual interest"
        else:
            title = (
                f"Ranking of {len(self)} columns by association with "
                f"'{self.target}' ({self.task})"
            )
        lines = [
            title,
            self.scores.round(3).to_string(index=False),
            *(f"! {warning}" for warning in self.warnings),
            self.note,
        ]
        return "\n".join(lines)

    def _repr_html_(self) -> str:
        """Displayed in notebooks: the table, then the warnings and the note."""
        if self.target is None:
            title = "<b>Visual interest</b>"
        else:
            title = (
                f"<b>Association with '{html.escape(self.target)}'</b> ({self.task})"
            )
        table: str = self.scores.round(3).to_html(index=False)
        warnings = "".join(
            f'<div style="color:#a15c00">⚠ {html.escape(w)}</div>'
            for w in self.warnings
        )
        note = f'<div style="color:#555"><i>{html.escape(self.note)}</i></div>'
        return f"<div>{title}{table}{warnings}{note}</div>"


def rank(
    data: DataSource,
    target: str | None = None,
    *,
    task: str | None = None,
    top: int | None = None,
    dictionary: DictionarySource = None,
    lang: str = "en",
) -> Ranking:
    """Rank the columns by the strength of their association with a target.

    Without a target, rank them by visual interest: a skewed distribution,
    extreme values, missing values or an imbalanced category deserve a look
    first (see ``INTEREST``).

    Args:
        data: A DataFrame (never modified), or the path of a data file.
        target: Column to explain or predict, e.g. ``"Survived"``, or None.
        task: Force the task (``"binary"``, ``"multiclass"``, ``"regression"``)
            when the detection is wrong.
        top: Keep only the ``top`` strongest columns in ``scores``.
        dictionary: Optional data dictionary: types, order, ``role: id`` or
            ``role: ignore`` to leave a column out.
        lang: Language of the warnings and the note, ``"en"`` or ``"fr"``.

    Returns:
        A ``Ranking``: ``r.task``, ``r.scores``, ``r.warnings``, ``r.note``;
        ``r["Sex"]`` (or ``r[0]``) is the ★ chart of a column against the
        target (without a target: its distribution), with its ``.why``;
        ``r.show(top=5)`` displays the first ones.

    Raises:
        ValueError: Unknown target, task or language, a target that cannot be
            one (identifier, free text, date, constant), or ``top`` below 1.

    Example:
        >>> import pandas as pd
        >>> df = pd.DataFrame({
        ...     "Sex": ["f", "m"] * 50,
        ...     "Age": [float(a % 70) for a in range(100)],
        ...     "Survived": [1, 0] * 50,
        ... })
        >>> r = rank(df, target="Survived")
        >>> r.scores
          variable    measure  strength    n
        0      Sex  cramers_v       1.0  100
        1      Age        eta       0.0  100
        >>> r.warnings[0]
        "'Sex' is almost perfectly associated with the target (1.00): check that it is not computed from the target."
    """  # noqa: E501
    words = Messages(lang)
    if top is not None and top < 1:
        raise ValueError(f"top must be 1 or more, got {top}. Or leave it out.")
    df = load(data, "rank")
    if target is not None:
        check_choice(target, df.columns, "column")
    known = load_dictionary(dictionary)
    known.check_columns(df.columns)
    if target is not None and known[target].role == "ignore":
        raise ValueError(
            f"Target '{target}' is marked 'role: ignore' in the data dictionary. "
            "Choose another target, or remove that role."
        )
    if task is not None and target is None:
        raise ValueError("task= needs a target. Give target=, or leave task out.")
    columns = profile(df, dictionary=known)
    if target is None:
        return _by_interest(columns, known, top, words)
    task = task_of(columns[target], task)

    rows: list[dict[str, Any]] = []
    warnings: list[str] = []
    for column in columns:
        name = column.name
        if name == target:
            continue
        reason = _excluded(column, known, words)
        if not reason:
            result = measure(columns, name, target, task)
            if pd.isna(result.value):
                reason = words.say("rank.reason_no_variation")
            else:
                rows.append(dict(zip(SCORE_COLUMNS, (name, *result), strict=True)))
                continue
        warnings.append(words.say("rank.excluded", column=name, reason=reason))

    scores = pd.DataFrame(rows, columns=list(SCORE_COLUMNS))
    # stable sort: equal strengths keep the order of the data
    scores = scores.sort_values("strength", ascending=False, kind="stable")
    if top is not None:
        scores = scores.head(top)
    scores = scores.reset_index(drop=True)
    leaks = [
        words.say("rank.leak", column=name, strength=words.decimal(strength, 2))
        for name, strength in zip(
            scores["variable"], scores["strength"].astype(float), strict=True
        )
        if strength >= LEAK_THRESHOLD
    ]
    note = words.say("rank.note")
    return Ranking(target, task, scores, leaks + warnings, note, columns, lang)


def _excluded(column: ColumnProfile, known: Dictionary, words: Messages) -> str:
    """Why a column is left out (role ignore, identifier...), or ""."""
    if known[column.name].role == "ignore":
        return words.say("rank.reason_ignore")
    if column.type in _EXCLUDED:
        return words.say(f"rank.reason_{_EXCLUDED[column.type]}")
    return ""


# ---------------------------------------------------------------------------
# Without a target: visual interest (EF-67)
# ---------------------------------------------------------------------------


def _by_interest(
    columns: Profile, known: Dictionary, top: int | None, words: Messages
) -> Ranking:
    """``rank(df)`` without a target: the most interesting columns first."""
    rows: list[dict[str, Any]] = []
    warnings: list[str] = []
    for column in columns:
        reason = _excluded(column, known, words)
        if reason:
            warnings.append(
                words.say("rank.excluded", column=column.name, reason=reason)
            )
            continue
        parts = interest(column)
        rows.append(
            {
                "variable": column.name,
                "score": combine(parts.values()),
                "reason": _reasons(column, parts, known, words),
            }
        )
    scores = pd.DataFrame(rows, columns=list(INTEREST_COLUMNS))
    scores = scores.sort_values("score", ascending=False, kind="stable")
    if top is not None:
        scores = scores.head(top)
    scores = scores.reset_index(drop=True)
    note = words.say("rank.note_interest")
    return Ranking(None, None, scores, warnings, note, columns, words.lang)


def interest(column: ColumnProfile) -> dict[str, float]:
    """The parts of the interest score of a column, each between 0 and 1.

    ``missing`` for every column; ``skew`` and ``outliers`` for a column drawn
    as numbers; ``imbalance`` for a column drawn as bars of categories (a
    count from 0 to 6 such as Parch, whose 1.5 × IQR rule would call every
    value above 0 "extreme"). See ``INTEREST``.

    Example:
        >>> import pandas as pd
        >>> from chartrank import profile
        >>> col = profile(pd.DataFrame({"x": ["a"] * 6 + ["b"] * 2 + [None] * 2}))["x"]
        >>> interest(col)
        {'missing': 0.2, 'imbalance': 0.5}
    """  # noqa: E501
    parts = {"missing": column.missing}
    drawn_as = plot_type(column.type, column.distinct)
    if drawn_as == "numeric":
        parts["skew"] = min(1.0, abs(_known(column.skew)) / INTEREST["skew"])
        parts["outliers"] = min(1.0, _known(column.outliers) / INTEREST["outliers"])
    elif drawn_as in ("category", "boolean"):
        top_share = _top_share(column)
        even = 1 / column.distinct  # share of each value if they were balanced
        parts["imbalance"] = max(0.0, (top_share - even) / (1 - even))
    return parts


def _known(value: float) -> float:
    """0 for an indicator that could not be computed (NaN)."""
    return 0.0 if math.isnan(value) else value


def _top_share(column: ColumnProfile) -> float:
    """Share of the most frequent value (also for counts such as Parch)."""
    return _known(column.top_share)


def combine(parts: Any) -> float:
    """Score of several parts between 0 and 1: 1 - (1 - a)(1 - b)...

    One strong part is enough for a high score, several parts add up, and the
    score never goes above 1. Each part fills a share of what is left:
    0.5 and 0.5 give 0.75.

    Example:
        >>> combine([0.5, 0.5]), combine([0.0, 0.2]), combine([])
        (0.75, 0.2, 0.0)
    """
    left = 1.0
    for part in parts:
        left *= 1 - part
    return round(1 - left, 6)


def _reasons(
    column: ColumnProfile, parts: dict[str, float], known: Dictionary, words: Messages
) -> str:
    """The parts large enough to be a reason, the largest first, in words."""
    values = {
        "skew": {"skew": words.decimal(column.skew, 1)},
        "outliers": {"share": words.share(column.outliers)},
        "missing": {"share": words.share(column.missing)},
        "imbalance": {
            "top": known[column.name].label_of(column.top),
            "share": words.share(column.top_share),
        },
    }
    named = sorted(
        (name for name, part in parts.items() if part >= INTEREST["reason_min"]),
        key=lambda name: -parts[name],  # sorted() is stable: ties keep their order
    )
    if not named:
        return words.say("rank.interest_none")
    return ", ".join(
        words.say(f"rank.interest_{name}", **values[name]) for name in named
    )


# ---------------------------------------------------------------------------
# The sentence of ``r[column].why``
# ---------------------------------------------------------------------------


def _strength(association: Association, words: Messages) -> str:
    """ "Cramér's V 0.54", "η 0.26", "Spearman 0.30"."""
    return words.say(
        "rank.strength",
        measure=words.say(f"rank.measure_{association.measure}"),
        value=words.decimal(association.value, 2),
    )


def _sentence(chart: RankedChart, association: Association, words: Messages) -> str:
    """One sentence with the numbers of the data; it never claims a cause.

    - two categories (Cramér's V): the share of a class of the target in the
      groups where it is the highest and the lowest;
    - a number and groups (η): the highest and the lowest median;
    - two numbers (Spearman): whether the target tends to rise or fall.
    """
    column, target = chart.column, chart.target
    assert target is not None  # only called against a target
    known = chart.profile.dictionary

    def name(of: str) -> str:
        return known[of].description or of

    strength = _strength(association, words)
    if association.value < WEAK_ASSOCIATION:
        return words.say(
            "rank.why_weak", x=name(column), target=name(target), strength=strength
        )
    rows = chart.profile.data[[column, target]].dropna()

    if association.measure == "spearman":
        rho = rows[column].rank().corr(rows[target].astype(float).rank())
        key = "rank.why_rises" if rho > 0 else "rank.why_falls"
        return words.say(key, x=name(column), target=name(target), strength=strength)

    if association.measure == "eta":
        number, by = (
            (target, column) if chart.task == "regression" else (column, target)
        )
        medians = rows[number].groupby(_groups(chart.spec, rows, by)).median()
        high, low = _extremes(medians)

        def value(median: Any) -> str:
            if pd.api.types.is_datetime64_any_dtype(rows[number]):
                return words.day(pd.Timestamp(median).date())
            return words.number(float(median), known[number].unit)

        return words.say(
            "rank.why_medians",
            number=name(number),
            by=name(by),
            high=value(medians[high]),
            high_group=known[by].label_of(high),
            low=value(medians[low]),
            low_group=known[by].label_of(low),
            strength=strength,
        )

    # Cramér's V: which share of the target changes the most between groups
    groups, goal = _groups(chart.spec, rows, column), rows[target]
    if chart.task == "binary":
        shown = positive_class(goal)
    else:  # the class whose share varies the most from one group to another
        table = pd.crosstab(groups, goal, normalize="index")
        shown = (table.max() - table.min()).idxmax()
    shares = (goal == shown).groupby(groups).mean()
    high, low = _extremes(shares)
    return words.say(
        "rank.why_shares",
        target=name(target),
        cls=known[target].label_of(shown),
        x=name(column),
        high_share=words.share(float(shares[high])),
        high_group=known[column].label_of(high),
        low_share=words.share(float(shares[low])),
        low_group=known[column].label_of(low),
        strength=strength,
    )


def _extremes(values: "pd.Series[Any]") -> tuple[Any, Any]:
    """The groups with the highest and the lowest value, always two different ones.

    With equal values (two medians of 28), ``idxmax`` and ``idxmin`` would both
    name the first group; after a stable sort, the first and the last differ.
    """
    ordered = values.sort_values(ascending=False, kind="stable")
    return ordered.index[0], ordered.index[-1]


def _groups(spec: ChartSpec, rows: pd.DataFrame, column: str) -> "pd.Series[Any]":
    """The groups of ``column`` as the chart draws them (top 10 + "Other")."""
    for role in ("x", "y"):
        if getattr(spec, role) == column:
            return drawn_groups(spec, rows, role)
    return rows[column]
