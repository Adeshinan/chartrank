"""Read text columns that really hold numbers, dates or yes/no answers.

Spreadsheets often store "1 200,50", "14/12/2026" or "Oui" as text. These
functions return a NEW converted Series (the user's data is never modified)
when at least ``min_share`` of the non-missing values can be read.
"""

from typing import Any

import pandas as pd

TRUE_WORDS = {"yes", "y", "true", "t", "oui", "o", "vrai"}
FALSE_WORDS = {"no", "n", "false", "f", "non", "faux"}

#: Notes explaining a conversion, shown in the profile.
NOTES = {
    "number": "numbers stored as text",
    "date": "dates stored as text",
    "boolean": "yes/no stored as text",
}

_DATE_SHAPE = (
    r"^\s*\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?\s*$"
)
_DAY_FIRST_FORMATS = ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y")


def interpret(
    series: "pd.Series[Any]", min_share: float = 0.95
) -> tuple["pd.Series[Any]", str | None]:
    """Convert a text column to booleans, dates or numbers when possible.

    Returns:
        The converted Series and the kind of conversion (``"boolean"``,
        ``"date"``, ``"number"``), or the Series unchanged and ``None``.
    """
    if not _is_text(series):
        return series, None
    values = series.dropna().astype(str).str.strip()
    values = values[values != ""]
    if values.empty:
        return series, None
    for kind, parser in (
        ("boolean", _booleans),
        ("date", _dates),
        ("number", _numbers),
    ):
        parsed = parser(series)
        if parsed is not None and parsed.notna().sum() >= min_share * len(values):
            return parsed, kind
    return series, None


def _is_text(series: "pd.Series[Any]") -> bool:
    return pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series)


def _clean(series: "pd.Series[Any]") -> "pd.Series[Any]":
    """Values as stripped text, missing values kept missing."""
    text = series.astype("string").str.strip()
    return text.where(text != "")


def _booleans(series: "pd.Series[Any]") -> "pd.Series[Any] | None":
    words = _clean(series).str.lower()
    known = words.dropna()
    if not known.isin(TRUE_WORDS | FALSE_WORDS).all():
        return None
    result = words.map(lambda w: w in TRUE_WORDS if isinstance(w, str) else pd.NA)
    return result.astype("boolean")


def _dates(series: "pd.Series[Any]") -> "pd.Series[Any] | None":
    text = _clean(series)
    known = text.dropna()
    if not known.str.match(_DATE_SHAPE).all():
        return None  # quick check: values must look like dates
    best: pd.Series[Any] | None = None
    for fmt in ("ISO8601", *_DAY_FIRST_FORMATS):
        parsed = pd.to_datetime(text, format=fmt, errors="coerce")
        if best is None or parsed.notna().sum() > best.notna().sum():
            best = parsed
    return best


def _numbers(series: "pd.Series[Any]") -> "pd.Series[Any] | None":
    """Numbers written the French or the English way.

    "1 200,50" and "1.200,50" -> 1200.5 (comma = decimal separator);
    "1,200.50" -> 1200.5; "12,5" -> 12.5. The LAST of "," and "." is the
    decimal separator; the other one separates thousands.
    """
    text = _clean(series).str.replace(
        "[\\s\u00a0\u202f']", "", regex=True
    )  # spaces, incl. non-breaking
    last_comma = text.str.rfind(",")
    last_dot = text.str.rfind(".")
    comma_decimal = last_comma > last_dot
    comma_style = text.str.replace(".", "", regex=False).str.replace(
        ",", ".", regex=False
    )
    dot_style = text.str.replace(",", "", regex=False)
    # several commas and no dot: they separate thousands ("1,200,000")
    many_commas = text.str.count(",") > 1
    normalised = dot_style.where(~comma_decimal | many_commas, comma_style)
    # plain float64: missing values become NaN, as Plotly and numpy expect
    return pd.to_numeric(normalised, errors="coerce").astype("float64")
