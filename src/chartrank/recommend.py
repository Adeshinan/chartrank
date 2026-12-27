"""Recommender: from one or two columns (and an intent) to a ranked list of charts.

The catalog gives the candidate charts; the guard rules (``guards.py``) then
remove, reorder or adjust them for these data (log scale, top 10...).
Explanations ("good for / avoid if") are written by ``explain.py``.
"""

from chartrank._messages import Messages
from chartrank._validation import check_choice
from chartrank.catalog import (
    INTENTS,
    MAX_PER_INTENT,
    candidates,
    plot_type,
    single_plot_type,
)
from chartrank.data import DataSource, load
from chartrank.dictionary import DictionarySource, load_dictionary
from chartrank.guards import Context, apply_guards
from chartrank.profile import ColumnProfile, Profile, profile
from chartrank.spec import ChartSpec

#: A gallery never shows more charts than this (EF-23).
MAX_CHARTS = 5

#: Plain-English names of the semantic types that can never be drawn.
_NOT_DRAWABLE = {
    "id": "an identifier",
    "text": "free text",
    "empty": "empty (no value)",
    "constant": "constant (a single value)",
}


def recommend(
    data: DataSource,
    x: str,
    y: str | None = None,
    intent: str | None = None,
    *,
    dictionary: DictionarySource = None,
    lang: str = "en",
) -> list[ChartSpec]:
    """Propose charts for one or two columns, the best one first.

    Args:
        data: A DataFrame (never modified), or the path of a CSV, Excel or
            Parquet file.
        x: First column.
        y: Second column, or None for a one-variable chart. If the catalog
            only knows the reverse order (e.g. ``x="Fare", y="Pclass"`` for
            ``compare``), the two columns are swapped so that the category is
            on the x axis.
        intent: One of ``INTENTS``, or None: then the charts are grouped by
            intent, at most 2 per intent (EF-24).
        dictionary: Optional data dictionary (YAML path or dict): types,
            order, roles... (see ``chartrank.dictionary``).
        lang: Language of the notes and cautions, ``"en"`` or ``"fr"``.

    Returns:
        Between 1 and 5 ``ChartSpec``, ranked from 1 (★) onwards.

    Raises:
        TypeError: If ``data`` is neither a DataFrame nor a path.
        ValueError: Unknown column or intent, column that cannot be drawn
            or marked ``role: ignore`` in the dictionary, or intent impossible
            for these columns (the message lists the possible intents).

    Example:
        >>> import pandas as pd
        >>> df = pd.DataFrame({"Pclass": [1, 2, 3, 3], "Fare": [80.0, 21.5, 7.9, 8.1]})
        >>> [spec.kind for spec in recommend(df, "Pclass", "Fare", "compare")]
        ['strip', 'box', 'violin', 'bar_median']
        >>> [(s.intent, s.kind) for s in recommend(df, "Pclass")]
        [('distribution', 'bar_sorted'), ('distribution', 'bar_100'), ('composition', 'donut')]
    """  # noqa: E501
    specs, _ = recommend_with_profile(
        data, x, y, intent, function="recommend", dictionary=dictionary, lang=lang
    )
    return specs


def recommend_with_profile(
    data: DataSource,
    x: str,
    y: str | None = None,
    intent: str | None = None,
    function: str = "recommend",
    dictionary: DictionarySource = None,
    lang: str = "en",
    first: tuple[str, ...] = (),
) -> tuple[list[ChartSpec], Profile]:
    """Like ``recommend``, and also return the profile of the columns used.

    The profile's ``data`` holds the columns as ChartRank reads them (e.g.
    text such as "1 200,50" converted to numbers): that is what the charts
    must be drawn from.

    ``first``: chart kinds put before the catalog's candidates of ``intent``
    (``rank()`` uses ``("bar_rate",)`` against a binary target). The guard
    rules apply to them as to the others.
    """
    words = Messages(lang)
    df = load(data, function)
    names = [x] if y is None else [x, y]
    for name in names:
        check_choice(name, df.columns, "column")
    if intent is not None:
        check_choice(intent, INTENTS, "intent")
    if x == y:
        raise ValueError(
            f"x and y are both '{x}'. Choose two different columns, or leave y "
            "out for a one-variable chart."
        )

    known = load_dictionary(dictionary)
    known.check_columns(df.columns)  # whole data: a typo anywhere is reported
    for name in names:
        if known[name].role == "ignore":
            raise ValueError(
                f"Column '{name}' is marked 'role: ignore' in the data "
                "dictionary. Choose another column, or remove that role."
            )
    columns = profile(df[names], dictionary=known.restrict(names))
    pair = _Pair(columns, x, y, words)

    if intent is None:
        specs = _grouped_by_intent(pair)
    else:
        specs = pair.guarded(intent, first)
        if not specs:
            raise ValueError(_impossible_intent_message(pair, intent))
    ranked = [
        spec.with_rank(rank) for rank, spec in enumerate(specs[:MAX_CHARTS], start=1)
    ]
    return ranked, columns


class _Pair:
    """The plot types of the column(s), and the catalog lookups on them."""

    def __init__(
        self, columns: Profile, x: str, y: str | None, words: Messages
    ) -> None:
        self.x, self.y = x, y
        if y is None:
            self.type_x = _plot_type_of(columns[x], single=True)
            self.type_y: str | None = None
            plot_types = {x: self.type_x}
        else:
            self.type_x = _plot_type_of(columns[x])
            self.type_y = _plot_type_of(columns[y])
            plot_types = {x: self.type_x, y: self.type_y}
        self.context = Context(columns.data, columns, plot_types, words=words)

    def lookup(self, intent: str) -> tuple[tuple[str, ...], str, str | None]:
        """Chart kinds of the catalog for an intent, and the (x, y) they need.

        The catalog may only know the other order (numbers on x, categories
        on y): then x and y are swapped.
        """
        x, y = self.x, self.y
        kinds = candidates(self.type_x, self.type_y, intent)
        if not kinds and self.type_y is not None and y is not None:
            kinds = candidates(self.type_y, self.type_x, intent)
            x, y = y, x
        return kinds, x, y

    def guarded(self, intent: str, first: tuple[str, ...] = ()) -> list[ChartSpec]:
        """The charts of an intent after the guard rules, best first.

        ``first`` is only added when the catalog has charts for this intent
        and x and y were not swapped.
        """
        kinds, x, y = self.lookup(intent)
        if kinds and x == self.x:
            kinds = (*first, *(kind for kind in kinds if kind not in first))
        specs = [ChartSpec(kind=kind, x=x, y=y, intent=intent) for kind in kinds]
        return apply_guards(specs, self.context)

    def possible_intents(self) -> list[str]:
        return [intent for intent in INTENTS if self.lookup(intent)[0]]


def _grouped_by_intent(pair: _Pair) -> list[ChartSpec]:
    """No intent given (EF-24): the first charts of each possible intent.

    At most ``MAX_PER_INTENT`` per intent, in the order of ``INTENTS``; a
    chart already shown for an earlier intent is not repeated.
    """
    intents = pair.possible_intents()
    if not intents:
        raise ValueError(_impossible_intent_message(pair, None))
    specs: list[ChartSpec] = []
    shown: set[str] = set()
    for intent in intents:
        guarded = pair.guarded(intent)
        new = [spec for spec in guarded if spec.kind not in shown][:MAX_PER_INTENT]
        shown.update(spec.kind for spec in new)
        specs += new
    return specs


def _plot_type_of(column: ColumnProfile, single: bool = False) -> str:
    """Plot type of one column, or a clear error if it cannot be drawn."""
    convert = single_plot_type if single else plot_type
    result = convert(column.type, column.distinct)
    if result is None:
        raise ValueError(
            f"Column '{column.name}' is {_NOT_DRAWABLE[column.type]} and cannot "
            "be drawn. Choose another column, or set its type in a data "
            "dictionary (dictionary=)."
        )
    return result


def _impossible_intent_message(pair: _Pair, intent: str | None) -> str:
    """Error message for EF-25: say which intents would work instead."""
    if pair.y is None:
        what = f"'{pair.x}' ({pair.type_x})"
    else:
        what = f"'{pair.x}' ({pair.type_x}) and '{pair.y}' ({pair.type_y})"
    possible = pair.possible_intents()
    start = f"No chart for intent '{intent}' with {what}." if intent else ""
    if possible:
        return f"{start} Possible intents for these columns: {', '.join(possible)}."
    return (
        f"{start} No chart is available for {what} in this version. Try other columns."
    ).strip()
