"""Tests for data input: a DataFrame or a CSV, Excel or Parquet file (EF-01)."""

from pathlib import Path

import pandas as pd
import pytest

import chartrank as cr
from chartrank.data import load


def test_a_dataframe_is_returned_as_is() -> None:
    df = pd.DataFrame({"a": [1, 2]})
    assert load(df) is df  # not copied, not modified


def test_csv_with_commas(tmp_path: Path) -> None:
    path = tmp_path / "data.csv"
    path.write_text("name,price\nTea,2.5\nCake,4\n", encoding="utf-8")
    df = load(path)
    assert list(df.columns) == ["name", "price"]
    assert df["price"].tolist() == [2.5, 4.0]


def test_french_csv_with_semicolons_and_windows_encoding(tmp_path: Path) -> None:
    # what Excel in French exports: ";" separator, cp1252 encoding, decimal comma
    path = tmp_path / "ventes.csv"
    path.write_bytes("produit;prix\nCafé;2,50\nThé;1 200,00\n".encode("cp1252"))
    df = load(path)
    assert list(df.columns) == ["produit", "prix"]
    assert df["produit"].tolist() == ["Café", "Thé"]
    p = cr.profile(path)
    assert p["prix"].note == "numbers stored as text"
    assert p.data["prix"].tolist() == [2.5, 1200.0]


def test_path_can_be_a_string(tmp_path: Path) -> None:
    path = tmp_path / "data.csv"
    path.write_text("a\n1\n2\n", encoding="utf-8")
    assert len(load(str(path))) == 2


def test_missing_file_is_a_clear_error(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="File not found.*Check the path"):
        load(tmp_path / "nope.csv")


def test_unsupported_extension_lists_the_formats(tmp_path: Path) -> None:
    path = tmp_path / "data.json"
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match=r"Unsupported file type '\.json'.*\.csv"):
        load(path)


def test_undecodable_text_is_a_clear_error(tmp_path: Path) -> None:
    path = tmp_path / "data.csv"
    path.write_bytes(b"a\n\x81\x8d\x8f\x90\x9d\n")  # bytes cp1252 cannot decode
    with pytest.raises(ValueError, match="Cannot decode"):
        load(path)


def test_wrong_type_is_a_clear_error() -> None:
    with pytest.raises(TypeError, match="expects a pandas DataFrame or a file path"):
        load(42, "profile")


@pytest.mark.parametrize(
    ("suffix", "reader", "extra"),
    [(".xlsx", "read_excel", "excel"), (".parquet", "read_parquet", "parquet")],
)
def test_missing_optional_reader_says_what_to_install(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    suffix: str,
    reader: str,
    extra: str,
) -> None:
    path = tmp_path / f"data{suffix}"
    path.write_bytes(b"not really a file")

    def no_package(*args: object, **kwargs: object) -> pd.DataFrame:
        raise ImportError("Missing optional dependency")

    monkeypatch.setattr(pd, reader, no_package)
    with pytest.raises(ImportError, match=rf"pip install chartrank\[{extra}\]"):
        load(path)


def test_optional_reader_is_used_when_installed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "data.xlsx"
    path.write_bytes(b"fake")
    monkeypatch.setattr(pd, "read_excel", lambda p: pd.DataFrame({"a": [1]}))
    assert load(path)["a"].tolist() == [1]


def test_suggest_accepts_a_path(tmp_path: Path) -> None:
    path = tmp_path / "shop.csv"
    rows = "\n".join(f"{g};{p},5" for g, p in zip("ABC" * 10, range(30), strict=True))
    path.write_text("group;price\n" + rows + "\n", encoding="utf-8")
    g = cr.suggest(path, x="group", y="price", intent="compare")
    assert g.best.spec.kind == "box"
    assert len(g.best.figure.data) >= 1  # drawn from the converted numbers
