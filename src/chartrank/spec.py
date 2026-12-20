"""ChartSpec: neutral, engine-independent description of a chart.

A ChartSpec says *what* to draw (which kind of chart, which columns, which
transformations), never *how* to draw it. The Plotly renderer and the code
generator both read the same ChartSpec, which guarantees that the exported
code reproduces the chart the user saw.
"""

import dataclasses
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ChartSpec:
    """Description of one proposed chart.

    Attributes:
        kind: Chart kind, e.g. ``"box"``, ``"violin"``, ``"scatter"``.
        x: Column on the x axis.
        y: Column on the y axis, or ``None`` for a one-variable chart.
        intent: What the chart shows: ``"compare"``, ``"distribution"``...
        transforms: Changes decided by the guard rules, each a tuple whose
            first item is its name, e.g. ``("log", "y")`` (log scale on the
            y axis), ``("top_n", "x", 10)``, ``("order", "x", ("Mon", "Tue"))``.
        title: Chart title (filled in later).
        rank: Position in the gallery; 1 is the recommended chart (★),
            0 means "not ranked yet".
        notes: Short facts shown under the chart ("177 rows without Age
            left out", "Fare on a log scale").
        cautions: Reasons to be careful with this chart, used by the "avoid
            if" explanations ("group 'Q' holds only 4 % of the rows").

    Example:
        >>> spec = ChartSpec(kind="box", x="Pclass", y="Fare", intent="compare")
        >>> spec.with_rank(1).is_best
        True
        >>> spec.add_transform(("log", "y")).get("log")
        [('y',)]
    """

    kind: str
    x: str
    y: str | None
    intent: str
    transforms: tuple[tuple[Any, ...], ...] = ()
    title: str = ""
    rank: int = 0
    notes: tuple[str, ...] = ()
    cautions: tuple[str, ...] = ()

    @property
    def is_best(self) -> bool:
        """True for the recommended chart (★)."""
        return self.rank == 1

    def with_rank(self, rank: int) -> "ChartSpec":
        """Return a copy of this spec with another rank (the spec is frozen)."""
        return dataclasses.replace(self, rank=rank)

    def get(self, name: str) -> list[tuple[Any, ...]]:
        """Arguments of every transform called ``name`` (empty list if none)."""
        return [t[1:] for t in self.transforms if t[0] == name]

    def add_transform(self, transform: tuple[Any, ...]) -> "ChartSpec":
        """Return a copy with one more transform."""
        return dataclasses.replace(self, transforms=(*self.transforms, transform))

    def add_note(self, note: str) -> "ChartSpec":
        """Return a copy with one more note (a note is never repeated)."""
        if note in self.notes:
            return self
        return dataclasses.replace(self, notes=(*self.notes, note))

    def add_caution(self, caution: str) -> "ChartSpec":
        """Return a copy with one more caution (never repeated)."""
        if caution in self.cautions:
            return self
        return dataclasses.replace(self, cautions=(*self.cautions, caution))
