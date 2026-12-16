"""Column profiling: semantic types and indicators.

For each column, ``profile()`` reports its semantic type (what the column
*means*: an identifier, a yes/no, a category...) next to its pandas dtype (how
it is *stored*), and a few indicators used later to pick and explain charts.
"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace
from typing import Any, cast

import numpy as np
import pandas as pd

from chartrank._parse import NOTES, interpret
from chartrank._types import FORCEABLE_TYPES, SEMANTIC_TYPES
from chartrank._validation import check_choice
from chartrank.data import DataSource, load
from chartrank.dictionary import (
    ColumnInfo,
    Dictionary,
    DictionarySource,
    load_dictionary,
)

__all__ = [
    "FORCEABLE_TYPES",
    "SEMANTIC_TYPES",
    "THRESHOLDS",
    "ColumnProfile",
    "Profile",
    "detect_type",
    "profile",
]

#: Detection thresholds (EF-04). Change them with ``detect_type(..., thresholds=)``.
THRESHOLDS: dict[str, float] = {
    # Labels with more distinct values than this are "high_cardinality".
    "category_max_distinct": 20,
    # Integers with more distinct values than this behave like "continuous".
    "discrete_max_distinct": 20,
    # A column needs at least this many values to be called an "id".
    "id_min_rows": 20,
    # Text whose values are this long on average (in characters) is "text".
    "text_min_mean_length": 20,
    # A text column is read as numbers, dates or yes/no when at least this
    # share of its values can be read that way.
    "parse_min_share": 0.95,
}

#: Types whose skewness and extreme values are computed.
_NUMERIC_TYPES = ("continuous", "discrete")
#: Types whose most frequent value is reported.
_LABEL_TYPES = (
    "category",
    "high_cardinality",
    "boolean",
    "ordinal",
    "discrete",
    "constant",
)


def detect_type(
    series: "pd.Series[Any]", thresholds: Mapping[str, float] | None = None
) -> str:
    """Guess the semantic type of one column.

    Missing values are ignored: only the non-missing values are examined.

    Args:
        series: The column to examine. It is never modified.
        thresholds: Detection thresholds; defaults to ``THRESHOLDS``.

    Returns:
        One of ``SEMANTIC_TYPES``:

        - ``empty``: no non-missing value at all;
        - ``constant``: a single distinct value;
        - ``boolean``: bool dtype, or exactly the two values 0 and 1;
        - ``date``: datetime dtype;
        - ``ordinal``: ordered pandas Categorical;
        - ``text``: strings whose mean length reaches ``text_min_mean_length``;
        - ``id``: every value different, with at least ``id_min_rows`` values
          (integers or strings);
        - ``discrete``: integers with at most ``discrete_max_distinct`` values;
        - ``continuous``: other numbers;
        - ``category``: labels with at most ``category_max_distinct`` values;
        - ``high_cardinality``: labels with more values than that.
    """
    t = THRESHOLDS if thresholds is None else thresholds
    values = series.dropna()
    n_values = len(values)
    n_distinct = values.nunique()
    all_different = n_distinct == n_values and n_values >= t["id_min_rows"]

    # 1. Nothing to look at, or nothing that varies: no chart makes sense.
    if n_values == 0:
        return "empty"
    if n_distinct == 1:
        return "constant"

    # 2. Types that the dtype states explicitly.
    #    bool is tested before numbers: for numpy, True is the number 1.
    if pd.api.types.is_bool_dtype(values):
        return "boolean"
    if pd.api.types.is_datetime64_any_dtype(values):
        return "date"
    if isinstance(values.dtype, pd.CategoricalDtype) and values.dtype.ordered:
        return "ordinal"

    # 3. Numbers.
    if pd.api.types.is_numeric_dtype(values):
        # Exactly 0 and 1 is a yes/no, even when stored as float because of
        # missing values ({0.0, 1.0} == {0, 1} in Python).
        if set(values.unique()) == {0, 1}:
            return "boolean"
        # Integers stored as float (because of missing values) still count.
        integral = pd.api.types.is_integer_dtype(values) or bool(
            (values % 1 == 0).all()
        )
        if integral and all_different:
            return "id"
        if integral and n_distinct <= t["discrete_max_distinct"]:
            return "discrete"
        return "continuous"

    # 4. Labels (strings, unordered categoricals...).
    #    Long text is tested before "id": names are all different but are text.
    if values.astype(str).str.len().mean() >= t["text_min_mean_length"]:
        return "text"
    if all_different:
        return "id"
    if n_distinct <= t["category_max_distinct"]:
        return "category"
    return "high_cardinality"


@dataclass(frozen=True)
class ColumnProfile:
    """What ChartRank knows about one column.

    Attributes:
        name: Column name.
        type: Semantic type (see ``detect_type``).
        dtype: How pandas stores the column in the user's data.
        missing: Share of missing values, between 0 and 1.
        distinct: Number of distinct non-missing values.
        skew: Asymmetry of numeric columns (NaN otherwise). Above 2, the
            distribution is strongly stretched and its mean is misleading.
        outliers: Share of extreme values (1.5 × IQR rule) of numeric
            columns (NaN otherwise).
        top: Most frequent value of label-like columns (None otherwise).
        top_share: Share of that value among non-missing values.
        note: How the column was read ("numbers stored as text", "type
            forced"...), or an empty string.
    """

    name: str
    type: str
    dtype: str
    missing: float
    distinct: int
    skew: float
    outliers: float
    top: object
    top_share: float
    note: str = ""


class Profile:
    """Semantic types and indicators of every column, as ``cr.profile`` returns.

    ``p["Fare"]`` gives one ``ColumnProfile``; ``p.to_frame()`` gives the whole
    profile as a pandas DataFrame (one row per column); in a notebook the
    profile is displayed as that table.
    """

    #: Columns of ``to_frame()``, in order.
    FIELDS = (
        "type", "dtype", "missing", "distinct", "skew",
        "outliers", "top", "top_share", "note",
    )  # fmt: skip

    def __init__(
        self,
        columns: list[ColumnProfile],
        data: pd.DataFrame,
        dictionary: Dictionary | None = None,
    ) -> None:
        self._columns = {column.name: column for column in columns}
        #: The data as ChartRank reads it: text holding numbers, dates or
        #: yes/no converted. A new DataFrame; the user's data is untouched.
        self.data = data
        #: The data dictionary used (empty if none): units, order, labels...
        self.dictionary = dictionary if dictionary is not None else Dictionary()

    def __getitem__(self, name: str) -> ColumnProfile:
        check_choice(name, self._columns, "column")
        return self._columns[name]

    def __iter__(self) -> Iterator[ColumnProfile]:
        return iter(self._columns.values())

    def __len__(self) -> int:
        return len(self._columns)

    def to_frame(self) -> pd.DataFrame:
        """The profile as a DataFrame: one row per column."""
        return pd.DataFrame(
            [[getattr(c, field) for field in self.FIELDS] for c in self],
            index=pd.Index(list(self._columns), name="column"),
            columns=list(self.FIELDS),
        )

    def __repr__(self) -> str:
        return f"Profile of {len(self)} columns\n{self.to_frame().round(3)}"

    def _repr_html_(self) -> str:
        """Displayed as a table in notebooks."""
        html: str = self.to_frame().round(3)._repr_html_()  # type: ignore[operator]
        return html


def profile(
    data: DataSource,
    *,
    dictionary: DictionarySource = None,
    types: Mapping[str, str] | None = None,
    thresholds: Mapping[str, float] | None = None,
) -> Profile:
    """Describe each column of a DataFrame or a data file.

    Text columns that hold numbers ("1 200,50"), dates ("14/12/2026") or yes/no
    answers ("Oui"/"Non") are read as such, on a copy: the user's data is
    never modified.

    The type of a column comes from, by priority: ``types=``, then the data
    dictionary (its ``type``, else ``role: id``, else an ``order`` that makes
    it ordinal), then the automatic detection.

    Args:
        data: A DataFrame, or the path of a CSV, Excel or Parquet file.
        dictionary: A data dictionary: the path of a YAML file or a dict with
            a ``columns`` section (see ``chartrank.dictionary``).
        types: Force the semantic type of some columns, e.g.
            ``{"Pclass": "ordinal"}``, when the detection is wrong.
        thresholds: Change some detection thresholds, e.g.
            ``{"category_max_distinct": 30}`` (see ``THRESHOLDS``).

    Returns:
        A ``Profile``: ``p["Fare"]``, ``p.to_frame()``, ``p.dictionary``,
        shown as a table in notebooks.

    Raises:
        TypeError: If ``data`` is neither a DataFrame nor a path.
        FileNotFoundError: If a file (data or dictionary) does not exist.
        ValueError: Unknown column in ``types`` or in the dictionary, unknown
            type or threshold (the message suggests the closest name), invalid
            dictionary, or an ``order`` that misses some values of the data.

    Example:
        >>> import pandas as pd
        >>> p = profile(pd.DataFrame({"price": ["1 200,50", "980,00", "15,90"]}))
        >>> p["price"].type, p["price"].note
        ('continuous', 'numbers stored as text')
    """
    df = load(data, "profile")
    known = load_dictionary(dictionary)
    known.check_columns(df.columns)
    forced = dict(types or {})
    for column, semantic_type in forced.items():
        check_choice(column, df.columns, "column")
        check_choice(semantic_type, FORCEABLE_TYPES, "type")
    t = dict(THRESHOLDS)
    for key, value in (thresholds or {}).items():
        check_choice(key, THRESHOLDS, "threshold")
        t[key] = value

    n_rows = len(df)
    converted: dict[str, pd.Series[Any]] = {}
    columns = []
    for name in df.columns:
        original = df[name]
        series, parsed_as = interpret(original, t["parse_min_share"])
        if parsed_as is not None:
            converted[name] = series
        info = known[name]
        _check_order(name, series, info.order)
        from_dictionary = _dictionary_type(info)
        notes = [NOTES[parsed_as]] if parsed_as else []
        if name in forced:
            semantic_type = forced[name]
            notes.append("type forced")
        elif from_dictionary:
            semantic_type = from_dictionary
            notes.append("type from dictionary")
        else:
            semantic_type = detect_type(series, t)
        if info.role == "ignore":
            notes.append("ignored (dictionary)")
        columns.append(
            _describe(str(name), series, semantic_type, str(original.dtype), n_rows)
        )
        columns[-1] = replace(columns[-1], note=", ".join(notes))
    data_read = df.assign(**converted) if converted else df
    return Profile(columns, data_read, known.restrict(df.columns))


def _dictionary_type(info: ColumnInfo) -> str:
    """Type set by the dictionary, or "" if it sets none.

    An explicit ``type`` wins; ``role: id`` means an identifier; an ``order``
    alone means the categories are ordered (ordinal).
    """
    if info.type:
        return info.type
    if info.role == "id":
        return "id"
    if info.order:
        return "ordinal"
    return ""


def _check_order(name: str, series: "pd.Series[Any]", order: tuple[Any, ...]) -> None:
    """Raise ValueError if the data holds values that ``order`` forgets."""
    if not order:
        return
    allowed = set(order)
    forgotten = [value for value in series.dropna().unique() if value not in allowed]
    if forgotten:
        shown = ", ".join(repr(_plain(v)) for v in sorted(forgotten, key=str)[:5])
        raise ValueError(
            f"Column '{name}': the 'order' of the data dictionary "
            f"{list(order)} misses {len(forgotten)} value(s) of the data: "
            f"{shown}. Add them to 'order' (check that numbers are not "
            "written as text, e.g. 1 and not '1')."
        )


def _plain(value: Any) -> Any:
    """numpy scalar -> Python value, for readable messages (np.int64(3) -> 3)."""
    return value.item() if isinstance(value, np.generic) else value


def _describe(
    name: str, series: "pd.Series[Any]", semantic_type: str, dtype: str, n_rows: int
) -> ColumnProfile:
    """Indicators of one (already interpreted) column."""
    values = series.dropna()
    numeric = semantic_type in _NUMERIC_TYPES and pd.api.types.is_numeric_dtype(values)
    top, top_share = None, np.nan
    if semantic_type in _LABEL_TYPES and len(values):
        counts = values.value_counts()
        top, top_share = counts.index[0], float(counts.iloc[0] / len(values))
    return ColumnProfile(
        name=name,
        type=semantic_type,
        dtype=dtype,
        missing=float(series.isna().sum() / n_rows) if n_rows else 0.0,
        distinct=int(values.nunique()),
        skew=float(cast(float, values.skew())) if numeric else np.nan,
        outliers=_outlier_share(values) if numeric else np.nan,
        top=top,
        top_share=top_share,
    )


def _outlier_share(values: "pd.Series[Any]") -> float:
    """Share of values outside [Q1 - 1.5 × IQR, Q3 + 1.5 × IQR].

    IQR (interquartile range) = Q3 - Q1, the width of the middle half of the
    values. Points outside the fences are the dots drawn beyond the whiskers
    of a box plot.
    """
    if values.empty:
        return np.nan
    q1, q3 = values.quantile(0.25), values.quantile(0.75)
    fence = 1.5 * (q3 - q1)
    outside = (values < q1 - fence) | (values > q3 + fence)
    return float(outside.mean())
