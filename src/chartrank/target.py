"""Target analysis: the kind of task, and how strongly a column goes with the target.

Two questions are answered here (EF-61, EF-62):

1. **What kind of task is the target?** ``binary`` (2 values), ``multiclass``
   (a few classes) or ``regression`` (a number), the vocabulary of FitRank.
2. **How strongly is a column associated with the target?** With a measure
   suited to the two types, always between 0 (no link) and 1 (perfect link),
   so that columns of different types can be ranked together:

   ===================  ======================  ===================
   column \\ target      categories              number
   ===================  ======================  ===================
   categories           Cramér's V              η (correlation ratio)
   number or date       η (target as groups)    abs(Spearman)
   ===================  ======================  ===================

Cramér's V and η are corrected for their bias: without the correction, a
column with many categories looks associated with anything, by chance alone.

A strong association is not a cause, and not the importance of the column in
a model: it only says that the two columns vary together.
"""

from typing import Any, NamedTuple

import numpy as np
import pandas as pd

from chartrank._validation import check_choice
from chartrank.catalog import plot_type
from chartrank.data import DataSource, load
from chartrank.dictionary import DictionarySource, load_dictionary
from chartrank.profile import ColumnProfile, Profile, profile

#: Kinds of task, as in FitRank.
TASKS = ("binary", "multiclass", "regression")
#: Most classes a whole-number target can have to be a ``multiclass`` task
#: (above: ``regression``).
MULTICLASS_MAX = 20

#: Measures returned by ``association``, and how they are written in a sentence.
MEASURES = {
    "cramers_v": "Cramér's V",
    "eta": "correlation ratio η (bias-corrected)",
    "spearman": "Spearman correlation (absolute value)",
}

#: Types a target can never have, and why.
_NO_TARGET = {
    "id": "an identifier",
    "text": "free text",
    "empty": "empty",
    "constant": "constant (a single value)",
    "date": "a date",
}
_NUMBER_TYPES = ("continuous", "discrete")


class Association(NamedTuple):
    """How strongly a column goes with the target.

    Attributes:
        measure: ``"cramers_v"``, ``"eta"`` or ``"spearman"`` (see ``MEASURES``).
        value: Between 0 (no link) and 1 (perfect link); NaN if it cannot be
            computed (fewer than 2 distinct values in the complete rows).
        n: Number of rows used: those where both columns have a value.
    """

    measure: str
    value: float
    n: int


def detect_task(
    data: DataSource,
    target: str,
    *,
    task: str | None = None,
    dictionary: DictionarySource = None,
) -> str:
    """Say which kind of task the target is.

    Args:
        data: A DataFrame (never modified), or the path of a data file.
        target: Column to explain or predict.
        task: Force the task (``"binary"``, ``"multiclass"``, ``"regression"``)
            when the detection is wrong; it is checked against the values.
        dictionary: Optional data dictionary (types, order, roles).

    Returns:
        ``"binary"``, ``"multiclass"`` or ``"regression"``.

    Raises:
        ValueError: Unknown column or task, a target that cannot be one
            (identifier, free text, date, constant), or a forced task that
            does not fit the values.

    Example:
        >>> import pandas as pd
        >>> df = pd.DataFrame({"Survived": [0, 1, 1, 0], "Fare": [7.25, 71.3, 8.05, 53.1]})
        >>> detect_task(df, "Survived"), detect_task(df, "Fare")
        ('binary', 'regression')
    """  # noqa: E501
    columns = _profile(data, [target], "detect_task", dictionary)
    return task_of(columns[target], task)


def association(
    data: DataSource,
    x: str,
    target: str,
    *,
    task: str | None = None,
    dictionary: DictionarySource = None,
) -> Association:
    """Measure how strongly a column is associated with the target.

    Rows where ``x`` or the target is missing are left out; ``n`` counts the
    rows used.

    Args:
        data: A DataFrame (never modified), or the path of a data file.
        x: Column to measure.
        target: Column to explain or predict.
        task: Force the task of the target (see ``detect_task``).
        dictionary: Optional data dictionary (types, order, roles).

    Returns:
        An ``Association``: ``(measure, value, n)``, value between 0 and 1.

    Raises:
        ValueError: Unknown column or task, ``x`` equal to the target, or a
            column that cannot be measured (identifier, free text, constant).

    Example:
        >>> import pandas as pd
        >>> df = pd.DataFrame({"Sex": ["f", "m"] * 50, "Survived": [1, 0] * 50})
        >>> association(df, "Sex", "Survived")
        Association(measure='cramers_v', value=1.0, n=100)
    """
    if x == target:
        raise ValueError(
            f"x and target are both '{x}'. Choose a column other than the target."
        )
    columns = _profile(data, [x, target], "association", dictionary)
    return measure(columns, x, target, task_of(columns[target], task))


def task_of(target: ColumnProfile, task: str | None = None) -> str:
    """Task of a profiled target column: the forced one (checked) or detected."""
    if target.type in _NO_TARGET:
        raise ValueError(
            f"Target '{target.name}' is {_NO_TARGET[target.type]} and cannot be "
            "a target. Choose another column, or set its type in a data "
            "dictionary (dictionary=)."
        )
    if task is None:
        return _detected_task(target)
    check_choice(task, TASKS, "task")
    if task == "binary" and target.distinct != 2:
        raise ValueError(
            f"task='binary' needs a target with 2 values; '{target.name}' has "
            f"{target.distinct}. Use task='multiclass', or leave task out."
        )
    if task == "regression" and target.type not in _NUMBER_TYPES:
        raise ValueError(
            f"task='regression' needs a numeric target; '{target.name}' is "
            f"{target.type}. Use task='binary' or 'multiclass', or leave task out."
        )
    if task == "multiclass" and target.type == "continuous":
        raise ValueError(
            f"task='multiclass' needs classes; '{target.name}' holds continuous "
            "numbers. Use task='regression', or leave task out."
        )
    return task


def _detected_task(target: ColumnProfile) -> str:
    if target.distinct == 2:
        return "binary"
    if target.type == "discrete" and target.distinct <= MULTICLASS_MAX:
        return "multiclass"  # e.g. a rating from 1 to 10
    if target.type in _NUMBER_TYPES:
        return "regression"
    return "multiclass"  # category, ordinal, many categories


def measure(columns: Profile, x: str, target: str, task: str) -> Association:
    """Association between ``x`` and the target, on already profiled columns.

    ``rank()`` profiles the data once and calls this for every column.
    """
    rows = columns.data[[x, target]].dropna()
    values, goal = rows[x], rows[target]
    x_is_number = _kind_of(columns[x]) == "number"
    if task == "regression":
        goal = goal.astype(float)
        if x_is_number:
            return Association("spearman", spearman(_numbers(values), goal), len(rows))
        return Association("eta", eta(goal, values), len(rows))
    if x_is_number:
        return Association("eta", eta(_numbers(values), goal), len(rows))
    return Association("cramers_v", cramers_v(values, goal), len(rows))


def _kind_of(column: ColumnProfile) -> str:
    """``"number"`` or ``"categories"``, as the charts see the column."""
    kind = plot_type(column.type, column.distinct)
    if kind is None:
        raise ValueError(
            f"Column '{column.name}' is {column.type} and cannot be measured "
            "against the target. Choose another column, or set its type in a "
            "data dictionary (dictionary=)."
        )
    # a date is measured as a number: does the target go up or down over time?
    return "number" if kind in ("numeric", "date") else "categories"


def positive_class(values: "pd.Series[Any]") -> Any:
    """The class whose rate is shown for a binary target: the larger value.

    1 rather than 0, True rather than False, "yes" rather than "no": the
    usual way to code "the event happened". Without any value, None.

    Example:
        >>> import pandas as pd
        >>> positive_class(pd.Series([0, 1, 1])), positive_class(pd.Series(["no", "yes"]))
        (1, 'yes')
    """  # noqa: E501
    # numpy scalars (np.int64(1)) become plain Python values (1)
    classes = [
        v.item() if isinstance(v, np.generic) else v for v in values.dropna().unique()
    ]
    if not classes:
        return None
    try:
        return max(classes)
    except TypeError:  # mixed types: compare them as text
        return max(classes, key=str)


def _numbers(values: "pd.Series[Any]") -> "pd.Series[float]":
    """Numbers, or dates as nanoseconds (only their order matters)."""
    if pd.api.types.is_datetime64_any_dtype(values):
        return values.astype("int64").astype(float)
    return values.astype(float)


# ---------------------------------------------------------------------------
# The three measures, each between 0 and 1
# ---------------------------------------------------------------------------


def spearman(x: "pd.Series[float]", y: "pd.Series[float]") -> float:
    """Absolute Spearman correlation: the Pearson correlation of the ranks.

    Working on ranks makes it robust to very skewed values (Fare) and catches
    any link that always rises or always falls, even when it is not a line.
    The sign (rising or falling) is dropped: only the strength is ranked.

    Example:
        >>> import pandas as pd
        >>> round(spearman(pd.Series([1.0, 2.0, 3.0]), pd.Series([1.0, 8.0, 27.0])), 6)
        1.0
    """  # noqa: E501
    rank_x, rank_y = x.rank(), y.rank()
    if rank_x.nunique() < 2 or rank_y.nunique() < 2:
        return float("nan")
    return abs(float(rank_x.corr(rank_y)))


def eta(values: "pd.Series[float]", groups: "pd.Series[Any]") -> float:
    """Correlation ratio η: how much of the spread of ``values`` the groups explain.

    η² = (spread between the group means) / (total spread). η is 0 when every
    group has the same mean, and 1 when the values never vary inside a group.

    With k groups, the group means differ a little by chance alone, so the
    plain η² is too high by about (k - 1) / n. As for Cramér's V, that part is
    removed (the "epsilon squared" correction): the spread expected by chance
    is (k - 1) times the mean spread inside the groups.

    Example:
        >>> import pandas as pd
        >>> eta(pd.Series([1.0, 1.0, 5.0, 5.0]), pd.Series(["a", "a", "b", "b"]))
        1.0
    """
    total = float(((values - values.mean()) ** 2).sum())
    if total == 0 or groups.nunique() < 2:
        return float("nan")
    grouped = values.groupby(groups.to_numpy())
    k, n = grouped.ngroups, len(values)
    if n <= k:
        return float("nan")  # one value per group: nothing to compare inside
    between = float((grouped.size() * (grouped.mean() - values.mean()) ** 2).sum())
    by_chance = (k - 1) * (total - between) / (n - k)
    return float(np.sqrt(max(0.0, between - by_chance) / total))


def cramers_v(x: "pd.Series[Any]", y: "pd.Series[Any]") -> float:
    """Cramér's V with the bias correction of Bergsma (2013).

    It starts from the chi-squared statistic of the contingency table: how far
    the counts are from what they would be if ``x`` and ``y`` were unrelated.
    The plain V grows with the number of categories even without any link;
    the correction removes that growth, so a column with 147 cabins is not
    ranked above a real link just for having many values.

    Example:
        >>> import pandas as pd
        >>> cramers_v(pd.Series(["a", "b"] * 10), pd.Series(["y", "n"] * 10))
        1.0
    """
    table = pd.crosstab(x, y).to_numpy().astype(float)
    n = float(table.sum())
    rows, cols = table.shape
    if rows < 2 or cols < 2 or n < 2:
        return float("nan")
    expected = np.outer(table.sum(axis=1), table.sum(axis=0)) / n
    chi2 = float(((table - expected) ** 2 / expected).sum())
    phi2 = max(0.0, chi2 / n - (rows - 1) * (cols - 1) / (n - 1))
    rows_corrected = rows - (rows - 1) ** 2 / (n - 1)
    cols_corrected = cols - (cols - 1) ** 2 / (n - 1)
    smaller = min(rows_corrected, cols_corrected) - 1
    if smaller <= 0:
        return float("nan")
    return min(1.0, float(np.sqrt(phi2 / smaller)))


def _profile(
    data: DataSource, names: list[str], function: str, dictionary: DictionarySource
) -> Profile:
    """Profile only the columns needed, after checking their names."""
    df = load(data, function)
    for name in names:
        check_choice(name, df.columns, "column")
    known = load_dictionary(dictionary)
    known.check_columns(df.columns)
    return profile(df[names], dictionary=known.restrict(names))
