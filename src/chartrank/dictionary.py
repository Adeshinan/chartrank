"""Data dictionary: what ChartRank cannot guess about the columns (EF-10 to EF-12).

A data dictionary gives, for some columns, a description and a unit (for
titles and axes), a type, the order of the categories, readable labels for
coded values, and a role (``id`` or ``ignore``). It is a YAML file or a Python
``dict`` with a ``columns`` section::

    columns:
      Fare:        {description: "Ticket price", unit: "£"}
      Pclass:      {type: ordinal, order: [1, 2, 3], labels: {1: "1st", 2: "2nd"}}
      PassengerId: {role: id}
      Name:        {role: ignore}

Every column and every key is optional. Priority when a type is set in several
places: ``types=`` > dictionary > automatic detection.
"""

import os
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from chartrank._types import FORCEABLE_TYPES
from chartrank._validation import check_choice

#: Keys allowed for one column.
KEYS = ("description", "unit", "type", "order", "labels", "role")
#: Roles: ``id`` (an identifier, never drawn), ``ignore`` (left out of charts
#: and of the ranking).
ROLES = ("id", "ignore")

_EXAMPLE = "columns:\n  Fare: {description: Ticket price, unit: £}"


@dataclass(frozen=True)
class ColumnInfo:
    """What the dictionary says about one column (everything optional).

    Attributes:
        description: Readable name, e.g. "Ticket price".
        unit: Unit of the values, e.g. "£".
        type: Semantic type chosen by the user, or None to detect it.
        order: Order of the categories, e.g. ``(1, 2, 3)``; empty if none.
        labels: Readable label of coded values, e.g. ``{1: "1st"}``.
        role: ``"id"``, ``"ignore"``, or None.

    Example:
        >>> ColumnInfo(description="Ticket price", unit="£").title("Fare")
        'Ticket price (£)'
    """

    description: str = ""
    unit: str = ""
    type: str | None = None
    order: tuple[Any, ...] = ()
    labels: Mapping[Any, str] = field(default_factory=dict)
    role: str | None = None

    def title(self, name: str) -> str:
        """Axis title: the description (or the column name) and the unit."""
        text = self.description or name
        return f"{text} ({self.unit})" if self.unit else text

    def label_of(self, value: Any) -> str:
        """Label of a value (1 or 1.0 -> "1st"), or the value itself as text."""
        if isinstance(value, float) and value.is_integer():
            value = int(value)  # integers become floats next to missing values
        texts = {str(key): label for key, label in self.labels.items()}
        return texts.get(str(value), str(value))


#: What a column absent from the dictionary gets: nothing set.
_NOTHING = ColumnInfo()


class Dictionary:
    """A validated data dictionary: ``d["Fare"]`` gives a ``ColumnInfo``.

    Asking for a column the dictionary does not mention gives an empty
    ``ColumnInfo`` (nothing set), not an error: every column is optional.
    """

    def __init__(self, columns: Mapping[str, ColumnInfo] | None = None) -> None:
        self._columns = dict(columns or {})

    def __getitem__(self, name: str) -> ColumnInfo:
        return self._columns.get(name, _NOTHING)

    def __contains__(self, name: object) -> bool:
        return name in self._columns

    def __iter__(self) -> Iterator[str]:
        return iter(self._columns)

    def __len__(self) -> int:
        return len(self._columns)

    def __repr__(self) -> str:
        return f"Dictionary of {len(self)} columns: {', '.join(self) or '-'}"

    def check_columns(self, columns: Iterable[str]) -> None:
        """Raise ValueError if the dictionary names a column absent from the data.

        The message suggests the closest column name ("Cabn" -> "Cabin").
        """
        names = [str(c) for c in columns]
        for name in self:
            if name not in names:
                try:
                    check_choice(name, names, "column")
                except ValueError as error:
                    raise ValueError(
                        f"The data dictionary describes a column that is not in "
                        f"the data. {error}"
                    ) from None

    def restrict(self, columns: Iterable[str]) -> "Dictionary":
        """A dictionary limited to some columns."""
        return Dictionary({c: self._columns[c] for c in columns if c in self})


#: What ``dictionary=`` accepts.
DictionarySource = Dictionary | Mapping[str, Any] | str | os.PathLike[str] | None


def load_dictionary(source: DictionarySource) -> Dictionary:
    """Read and check a data dictionary.

    Args:
        source: The path of a YAML file, a ``dict`` with a ``columns``
            section, an existing ``Dictionary``, or None (empty dictionary).

    Returns:
        A ``Dictionary``.

    Raises:
        FileNotFoundError: If the YAML file does not exist.
        ValueError: Invalid YAML, missing ``columns`` section, unknown key,
            type or role, or a value of the wrong kind. The message says
            which column is wrong and how to fix it.

    Example:
        >>> d = load_dictionary({"columns": {"Pclass": {"order": [1, 2, 3]}}})
        >>> d["Pclass"].order
        (1, 2, 3)
    """
    if source is None:
        return Dictionary()
    if isinstance(source, Dictionary):
        return source
    if isinstance(source, str | os.PathLike):
        source = _read_yaml(Path(source))
    if not isinstance(source, Mapping):
        raise TypeError(
            "dictionary= expects the path of a YAML file or a dict, got "
            f"{type(source).__name__}. Example:\n{_EXAMPLE}"
        )
    return _parse(source)


def _read_yaml(path: Path) -> Any:
    if not path.is_file():
        raise FileNotFoundError(
            f"Data dictionary not found: '{path}'. Check the path, or pass a dict."
        )
    try:
        # safe_load: plain data only, never runs code found in the file
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as error:
        raise ValueError(
            f"The data dictionary '{path}' is not valid YAML: {error}"
        ) from None


def _parse(content: Mapping[Any, Any]) -> Dictionary:
    """Check the whole dictionary and build it."""
    if not content:
        return Dictionary()
    for key in content:
        if key != "columns":
            raise ValueError(
                f"Unknown section '{key}' in the data dictionary. Put the columns "
                f"under a 'columns' section, e.g.:\n{_EXAMPLE}"
            )
    columns = content["columns"] or {}
    if not isinstance(columns, Mapping):
        raise ValueError(
            "The 'columns' section of the data dictionary must map each column "
            f"name to its settings, e.g.:\n{_EXAMPLE}"
        )
    return Dictionary(
        {str(name): _column(str(name), entry) for name, entry in columns.items()}
    )


def _column(name: str, entry: Any) -> ColumnInfo:
    """Check the settings of one column and build its ``ColumnInfo``."""
    if entry is None:
        return _NOTHING
    if not isinstance(entry, Mapping):
        raise ValueError(
            f"Column '{name}' in the data dictionary must be a set of keys "
            f"({', '.join(KEYS)}), got {entry!r}."
        )
    for key in entry:
        _check(name, str(key), KEYS, "key")

    semantic_type = entry.get("type")
    if semantic_type is not None:
        _check(name, str(semantic_type), FORCEABLE_TYPES, "type")
    role = entry.get("role")
    if role is not None:
        _check(name, str(role), ROLES, "role")

    order = entry.get("order") or []
    if not isinstance(order, list | tuple):
        raise ValueError(
            f"Column '{name}': 'order' must be a list of values, e.g. [1, 2, 3]; "
            f"got {order!r}."
        )
    if len(set(order)) != len(order):
        raise ValueError(f"Column '{name}': 'order' lists a value twice: {order}.")
    labels = entry.get("labels") or {}
    if not isinstance(labels, Mapping):
        raise ValueError(
            f"Column '{name}': 'labels' must map each value to its label, e.g. "
            f'{{1: "1st", 2: "2nd"}}; got {labels!r}.'
        )

    return ColumnInfo(
        description=str(entry.get("description") or ""),
        unit=str(entry.get("unit") or ""),
        type=None if semantic_type is None else str(semantic_type),
        order=tuple(order),
        labels={value: str(label) for value, label in labels.items()},
        role=None if role is None else str(role),
    )


def _check(name: str, value: str, choices: Iterable[str], what: str) -> None:
    """``check_choice``, with the name of the dictionary column in the message."""
    try:
        check_choice(value, choices, what)
    except ValueError as error:
        raise ValueError(f"Column '{name}' in the data dictionary: {error}") from None
