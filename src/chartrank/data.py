"""Data input: a pandas DataFrame, or the path of a CSV, Excel or Parquet file (EF-01).

The user's DataFrame is returned as is (never copied, never modified); files
are read into a new DataFrame.
"""

import csv
import os
from pathlib import Path

import pandas as pd

#: File extensions understood by ``load`` and the reader used for each.
FORMATS = {".csv": "csv", ".txt": "csv", ".tsv": "csv", ".xlsx": "excel",
           ".xls": "excel", ".parquet": "parquet", ".pq": "parquet"}  # fmt: skip

DataSource = pd.DataFrame | str | os.PathLike[str]


def load(data: object, function: str = "load") -> pd.DataFrame:
    """Return ``data`` as a DataFrame.

    Args:
        data: A DataFrame, or the path of a ``.csv``, ``.xlsx`` or ``.parquet``
            file.
        function: Name of the public function, used in error messages.

    Raises:
        TypeError: If ``data`` is neither a DataFrame nor a path.
        FileNotFoundError: If the file does not exist.
        ValueError: If the file extension is not supported.
        ImportError: If the optional reader (Excel, Parquet) is not installed.
    """
    if isinstance(data, pd.DataFrame):
        return data
    if not isinstance(data, str | os.PathLike):
        raise TypeError(
            f"{function}() expects a pandas DataFrame or a file path, got "
            f"{type(data).__name__}. Convert your data first, e.g. "
            "pd.DataFrame(data), or pass the path of a CSV, Excel or Parquet file."
        )
    path = Path(data)
    if not path.is_file():
        raise FileNotFoundError(
            f"File not found: '{path}'. Check the path, or pass a DataFrame instead."
        )
    kind = FORMATS.get(path.suffix.lower())
    if kind == "csv":
        return _read_csv(path)
    if kind == "excel":
        return _read_optional(pd.read_excel, path, "Excel", "excel")
    if kind == "parquet":
        return _read_optional(pd.read_parquet, path, "Parquet", "parquet")
    raise ValueError(
        f"Unsupported file type '{path.suffix}' for '{path.name}'. "
        f"Supported: {', '.join(sorted(FORMATS))}. "
        "Or read the file yourself and pass a DataFrame."
    )


def _read_csv(path: Path) -> pd.DataFrame:
    """Read a CSV, guessing the separator (`,` or `;`...) and the encoding.

    French spreadsheets often export with `;` as separator and the Windows
    encoding (cp1252) instead of UTF-8.
    """
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            sample = path.read_text(encoding=encoding)[:8192]
        except UnicodeDecodeError:
            continue
        try:
            separator = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
        except csv.Error:
            separator = ","
        return pd.read_csv(path, sep=separator, encoding=encoding)
    raise ValueError(
        f"Cannot decode '{path.name}' as UTF-8 or Windows-1252 text. "
        "Re-save it as UTF-8, or read it yourself and pass a DataFrame."
    )


def _read_optional(reader: object, path: Path, name: str, extra: str) -> pd.DataFrame:
    """Read with a pandas reader that needs an optional package."""
    try:
        result: pd.DataFrame = reader(path)  # type: ignore[operator]
    except ImportError as error:
        raise ImportError(
            f"Reading {name} files needs an extra package: "
            f"pip install chartrank[{extra}]. CSV files work without it."
        ) from error
    return result
