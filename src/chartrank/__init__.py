"""ChartRank: suggests and explains the right chart for your data and intent."""

from chartrank.dictionary import ColumnInfo, Dictionary
from chartrank.explain import explain
from chartrank.gallery import Chart, Gallery, suggest
from chartrank.profile import ColumnProfile, Profile, profile
from chartrank.rank import Ranking, rank
from chartrank.render.theme import set_theme

__version__ = "0.1.0"

__all__ = [
    "Chart",
    "ColumnInfo",
    "ColumnProfile",
    "Dictionary",
    "Gallery",
    "Profile",
    "Ranking",
    "__version__",
    "explain",
    "profile",
    "rank",
    "set_theme",
    "suggest",
]
