"""The semantic types of a column, shared by the profiler and the dictionary."""

#: Semantic types that ``detect_type`` can return.
SEMANTIC_TYPES = (
    "id",
    "boolean",
    "date",
    "ordinal",
    "discrete",
    "continuous",
    "category",
    "high_cardinality",
    "text",
    "empty",
    "constant",
)

#: Types a user can force with ``types=`` or a data dictionary (the others are
#: found, not chosen).
FORCEABLE_TYPES = tuple(t for t in SEMANTIC_TYPES if t not in ("empty", "constant"))
