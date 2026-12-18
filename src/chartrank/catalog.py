"""Chart catalog.

Declarative table mapping (plot type of x, plot type of y, intent) to the
candidate charts, in the specification's order (sections 6.1 and 6.2): the
first one is the default recommendation (★). One-variable rows have ``None``
as the plot type of y. Adding a chart means adding a word to a list, not
writing a new ``if``.
"""

#: Intents accepted by ``suggest()`` and ``recommend()`` (EF-20).
INTENTS = ("distribution", "compare", "relationship", "composition", "trend")

#: A discrete column with at most this many distinct values is drawn as a
#: category (decision of 16 Nov 2026, e.g. Pclass with 3 values). Alone, a
#: category with more values than this is drawn as "many_categories" (top 10).
DISCRETE_AS_CATEGORY_MAX = 10

#: A donut never has more slices than this (section 6.4: no misleading pie).
DONUT_MAX_SLICES = 5

#: Without an intent, at most this many charts per intent (EF-24).
MAX_PER_INTENT = 2

#: Semantic type (from the profiler) -> plot type (how to draw it).
#: ``None`` means the column is never drawn (identifiers, free text...).
_PLOT_TYPES: dict[str, str | None] = {
    "continuous": "numeric",
    "category": "category",
    "ordinal": "category",  # keeps its natural order when drawn
    "high_cardinality": "category",  # the top N rule applies later
    "boolean": "boolean",
    "date": "date",
    "id": None,
    "text": None,
    "empty": None,
    "constant": None,
}

_CAT_CAT = ("grouped_bar", "stacked_bar_100", "count_heatmap")
_CAT_ONE = ("bar_sorted", "bar_100")

#: (plot type of x, plot type of y or None, intent) -> chart kinds, ★ first.
#: Order adjusted after the golden test (decision of 15 Dec 2026): density curves
#: before overlaid histograms, line + rolling mean before the raw line, rate by
#: bin before box plots for a boolean. The donut (decision of 15 Dec 2026) is
#: only a proposal for a composition, never ★, and only up to 5 slices.
CATALOG: dict[tuple[str, str | None, str], tuple[str, ...]] = {
    # --- One variable (section 6.1) -------------------------------------------
    ("numeric", None, "distribution"): (
        "histogram",
        "box_single",
        "violin_single",
        "density",
        "ecdf",
    ),
    ("category", None, "distribution"): _CAT_ONE,
    ("category", None, "composition"): (*_CAT_ONE, "donut"),
    ("many_categories", None, "distribution"): ("bar_top", "treemap"),
    ("ordinal", None, "distribution"): ("bar_ordered", "bar_cumulative"),
    ("boolean", None, "composition"): ("bar_100", "bar_sorted", "donut"),
    ("date", None, "trend"): ("count_line", "count_bar_period"),
    # --- Two variables (section 6.2) ------------------------------------------
    ("category", "numeric", "compare"): ("box", "violin", "bar_median", "strip"),
    ("category", "numeric", "distribution"): ("density_by_group", "histogram_overlay"),
    ("numeric", "numeric", "relationship"): (
        "scatter",
        "density_heatmap",
        "scatter_trend",
    ),
    ("category", "category", "compare"): _CAT_CAT,
    ("category", "category", "composition"): _CAT_CAT,
    ("date", "numeric", "trend"): ("line_rolling", "line", "area"),
    ("date", "category", "composition"): ("stacked_area_100", "stacked_bar_period"),
    ("numeric", "boolean", "compare"): (
        "rate_by_bin",
        "box_by_class",
        "histogram_by_class",
    ),
}

#: Plot types that fall back to "category" when they have no row of their own.
_FALLBACK = {"boolean": "category", "ordinal": "category"}


def plot_type(semantic_type: str, n_distinct: int) -> str | None:
    """Turn a semantic type into a plot type.

    Args:
        semantic_type: Type detected by the profiler (e.g. ``"discrete"``).
        n_distinct: Number of distinct values of the column.

    Returns:
        ``"numeric"``, ``"category"``, ``"boolean"``, ``"date"``, or ``None``
        if the column cannot be drawn.

    Example:
        >>> plot_type("discrete", 3), plot_type("discrete", 15)
        ('category', 'numeric')
    """
    if semantic_type == "discrete":
        return "category" if n_distinct <= DISCRETE_AS_CATEGORY_MAX else "numeric"
    return _PLOT_TYPES[semantic_type]


def single_plot_type(semantic_type: str, n_distinct: int) -> str | None:
    """Plot type of a column drawn ALONE (section 6.1).

    Like ``plot_type``, with two finer types: ``"ordinal"`` (bars in their
    natural order) and ``"many_categories"`` (more than 10 values: top 10).

    Example:
        >>> single_plot_type("ordinal", 3), single_plot_type("category", 15)
        ('ordinal', 'many_categories')
    """
    result = plot_type(semantic_type, n_distinct)
    if result == "category":
        if n_distinct > DISCRETE_AS_CATEGORY_MAX:
            return "many_categories"
        if semantic_type == "ordinal":
            return "ordinal"
    return result


def candidates(type_x: str, type_y: str | None, intent: str) -> tuple[str, ...]:
    """Return the candidate chart kinds, ★ first, or ``()`` if none.

    ``type_y`` is ``None`` for a single column. A boolean or an ordinal that
    has no row of its own is drawn as a category (e.g. Survived vs Fare uses
    the category vs numeric charts).
    """
    fallback_x = _FALLBACK.get(type_x, type_x)
    fallback_y = None if type_y is None else _FALLBACK.get(type_y, type_y)
    for tx, ty in ((type_x, type_y), (fallback_x, fallback_y)):
        kinds = CATALOG.get((tx, ty, intent))
        if kinds:
            return kinds
    return ()


def possible_intents(type_x: str, type_y: str | None) -> list[str]:
    """List the intents that have at least one chart for these plot types."""
    return [intent for intent in INTENTS if candidates(type_x, type_y, intent)]


def allowed(kind: str, n_distinct_x: int) -> bool:
    """False for a chart that would mislead with this data.

    For now: a donut with more than ``DONUT_MAX_SLICES`` slices (the other
    guard rules come in task 2.4).
    """
    return not (kind == "donut" and n_distinct_x > DONUT_MAX_SLICES)
