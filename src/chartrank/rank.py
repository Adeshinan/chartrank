"""``rank(df, target=)``: which columns to look at first (EF-60, EF-65, EF-68).

Every column is measured against the target with ``chartrank.target``
(Cramér's V, correlation ratio η or Spearman, all between 0 and 1), then the
columns are sorted from the strongest association to the weakest.

Columns that cannot be measured (identifiers, free text, constant...) are left
out and listed in ``warnings``, as are associations so strong (≥ 0.95) that
the column is probably computed from the target: a *data leak*.
"""

import html
from typing import Any

import pandas as pd

from chartrank._messages import Messages
from chartrank._validation import check_choice
from chartrank.data import DataSource, load
from chartrank.dictionary import DictionarySource, load_dictionary
from chartrank.profile import Profile, profile
from chartrank.target import measure, task_of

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


class Ranking:
    """What ``rank()`` returns: the columns sorted by association with the target.

    Attributes:
        target: The target column.
        task: ``"binary"``, ``"multiclass"`` or ``"regression"``.
        scores: DataFrame with one row per measured column, strongest first:
            ``variable``, ``measure`` (``cramers_v``, ``eta``, ``spearman``),
            ``strength`` (0 to 1) and ``n`` (rows used).
        warnings: Columns left out, and probable data leaks.
        note: Reminder that an association is not an importance in a model.
        profile: Profile of the data, as ChartRank reads it.
    """

    def __init__(
        self,
        target: str,
        task: str,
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

    def __len__(self) -> int:
        return len(self.scores)

    def __repr__(self) -> str:
        lines = [
            f"Ranking of {len(self)} columns by association with "
            f"'{self.target}' ({self.task})",
            self.scores.round(3).to_string(index=False),
            *(f"! {warning}" for warning in self.warnings),
            self.note,
        ]
        return "\n".join(lines)

    def _repr_html_(self) -> str:
        """Displayed in notebooks: the table, then the warnings and the note."""
        title = f"<b>Association with '{html.escape(self.target)}'</b> ({self.task})"
        table: str = self.scores.round(3).to_html(index=False)
        warnings = "".join(
            f'<div style="color:#a15c00">⚠ {html.escape(w)}</div>'
            for w in self.warnings
        )
        note = f'<div style="color:#555"><i>{html.escape(self.note)}</i></div>'
        return f"<div>{title}{table}{warnings}{note}</div>"


def rank(
    data: DataSource,
    target: str,
    *,
    task: str | None = None,
    top: int | None = None,
    dictionary: DictionarySource = None,
    lang: str = "en",
) -> Ranking:
    """Rank the columns by the strength of their association with a target.

    Args:
        data: A DataFrame (never modified), or the path of a data file.
        target: Column to explain or predict, e.g. ``"Survived"``.
        task: Force the task (``"binary"``, ``"multiclass"``, ``"regression"``)
            when the detection is wrong.
        top: Keep only the ``top`` strongest columns in ``scores``.
        dictionary: Optional data dictionary: types, order, ``role: id`` or
            ``role: ignore`` to leave a column out.
        lang: Language of the warnings and the note, ``"en"`` or ``"fr"``.

    Returns:
        A ``Ranking``: ``r.task``, ``r.scores``, ``r.warnings``, ``r.note``.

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
    check_choice(target, df.columns, "column")
    known = load_dictionary(dictionary)
    known.check_columns(df.columns)
    if known[target].role == "ignore":
        raise ValueError(
            f"Target '{target}' is marked 'role: ignore' in the data dictionary. "
            "Choose another target, or remove that role."
        )
    columns = profile(df, dictionary=known)
    task = task_of(columns[target], task)

    rows: list[dict[str, Any]] = []
    warnings: list[str] = []
    for column in columns:
        name = column.name
        if name == target:
            continue
        if known[name].role == "ignore":
            reason = words.say("rank.reason_ignore")
        elif column.type in _EXCLUDED:
            reason = words.say(f"rank.reason_{_EXCLUDED[column.type]}")
        else:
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
