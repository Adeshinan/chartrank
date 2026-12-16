"""Recommender: from two columns and an intent to a ranked list of charts.

Catalog only for now. Guard rules (log scale, top N...) and
explanations ("good for / avoid if") come in tasks 2.4 and 2.5.
"""

from chartrank._validation import check_choice
from chartrank.catalog import INTENTS, candidates, plot_type, possible_intents
from chartrank.data import DataSource, load
from chartrank.dictionary import DictionarySource, load_dictionary
from chartrank.profile import ColumnProfile, Profile, profile
from chartrank.spec import ChartSpec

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
    y: str,
    intent: str,
    *,
    dictionary: DictionarySource = None,
) -> list[ChartSpec]:
    """Propose charts for two columns and an intent, the best one first.

    Args:
        data: A DataFrame (never modified), or the path of a CSV, Excel or
            Parquet file.
        x: First column.
        y: Second column. If the catalog only knows the reverse order
            (e.g. ``x="Fare", y="Pclass"`` for ``compare``), the two columns
            are swapped so that the category is on the x axis.
        intent: One of ``INTENTS``.
        dictionary: Optional data dictionary (YAML path or dict): types,
            order, roles... (see ``chartrank.dictionary``).

    Returns:
        Between 1 and 5 ``ChartSpec``, ranked from 1 (★) onwards.

    Raises:
        TypeError: If ``data`` is neither a DataFrame nor a path.
        ValueError: Unknown column or intent, column that cannot be drawn
            or marked ``role: ignore`` in the dictionary,
            or intent impossible for these columns (the message lists the
            possible intents).

    Example:
        >>> import pandas as pd
        >>> df = pd.DataFrame({"Pclass": [1, 2, 3, 3], "Fare": [80.0, 21.5, 7.9, 8.1]})
        >>> [spec.kind for spec in recommend(df, "Pclass", "Fare", "compare")]
        ['box', 'violin', 'bar_median', 'strip']
    """  # noqa: E501
    specs, _ = recommend_with_profile(
        data, x, y, intent, function="recommend", dictionary=dictionary
    )
    return specs


def recommend_with_profile(
    data: DataSource,
    x: str,
    y: str,
    intent: str,
    function: str = "recommend",
    dictionary: DictionarySource = None,
) -> tuple[list[ChartSpec], Profile]:
    """Like ``recommend``, and also return the profile of the two columns.

    The profile's ``data`` holds the columns as ChartRank reads them (e.g.
    text such as "1 200,50" converted to numbers): that is what the charts
    must be drawn from.
    """
    df = load(data, function)
    check_choice(x, df.columns, "column")
    check_choice(y, df.columns, "column")
    check_choice(intent, INTENTS, "intent")
    if x == y:
        raise ValueError(
            f"x and y are both '{x}'. Choose two different columns, "
            "or use a one-variable chart (coming in a later version)."
        )

    known = load_dictionary(dictionary)
    known.check_columns(df.columns)  # whole data: a typo anywhere is reported
    for name in (x, y):
        if known[name].role == "ignore":
            raise ValueError(
                f"Column '{name}' is marked 'role: ignore' in the data "
                "dictionary. Choose another column, or remove that role."
            )
    columns = profile(df[[x, y]], dictionary=known.restrict([x, y]))
    type_x = _plot_type_of(columns[x])
    type_y = _plot_type_of(columns[y])

    kinds = candidates(type_x, type_y, intent)
    if not kinds:
        # The catalog may only know the other order: put the columns back.
        kinds = candidates(type_y, type_x, intent)
        if kinds:
            x, y = y, x
    if not kinds:
        raise ValueError(_impossible_intent_message(x, y, type_x, type_y, intent))

    specs = [
        ChartSpec(kind=kind, x=x, y=y, intent=intent, rank=rank)
        for rank, kind in enumerate(kinds, start=1)
    ]
    return specs, columns


def _plot_type_of(column: ColumnProfile) -> str:
    """Plot type of one column, or a clear error if it cannot be drawn."""
    result = plot_type(column.type, column.distinct)
    if result is None:
        raise ValueError(
            f"Column '{column.name}' is {_NOT_DRAWABLE[column.type]} and cannot "
            "be drawn. Choose another column, or set its type in a data "
            "dictionary (dictionary=)."
        )
    return result


def _impossible_intent_message(
    x: str, y: str, type_x: str, type_y: str, intent: str
) -> str:
    """Error message for EF-25: say which intents would work instead."""
    possible = possible_intents(type_x, type_y) or possible_intents(type_y, type_x)
    start = (
        f"No chart for intent '{intent}' with '{x}' ({type_x}) and '{y}' ({type_y})."
    )
    if possible:
        return f"{start} Possible intents for these columns: {', '.join(possible)}."
    return (
        f"{start} No chart is available for this pair of columns in this version. "
        "Try another pair of columns."
    )
