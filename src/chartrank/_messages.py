"""Sentences and numbers in the user's language (EF-44).

Every sentence comes from a template of ``locales/<lang>.yaml``; the code only
fills in values computed from the data. No text is ever generated freely.
"""

import math
from datetime import date
from functools import cache
from importlib.resources import files

import yaml

from chartrank._validation import check_choice

#: Languages of the explanations; the first one is the default.
LANGUAGES = ("en", "fr")

#: Units written before the number in English: £14.45 (but 14,45 £ in French).
_CURRENCIES = ("£", "$", "€")


class Messages:
    """Templates and number formats of one language.

    Example:
        >>> en, fr = Messages("en"), Messages("fr")
        >>> en.number(1234.5, "£"), fr.number(1234.5, "£")
        ('£1,234.5', '1 234,5 £')
        >>> en.share(0.6476), fr.share(0.6476)
        ('64.8%', '64,8 %')
        >>> fr.say("notes.missing", 177, column="Age")
        '177 lignes sans Age exclues.'
    """

    def __init__(self, lang: str = "en") -> None:
        check_choice(lang, LANGUAGES, "language")
        self.lang = lang
        self.templates = load_templates(lang)

    def say(self, key: str, n: object = None, **values: object) -> str:
        """Fill the template ``key`` (e.g. ``"good_for.box"``).

        A whole number ``n`` is formatted as ``{n}``, and ``key`` + ``"_one"``
        is used for 1 when that template exists.
        """
        if n is not None:
            values["n"] = self.count(n) if isinstance(n, int) else n
            if n == 1 and f"{key}_one" in self.templates:
                key = f"{key}_one"
        return self.templates[key].format(**values)

    def count(self, value: int) -> str:
        """A whole number: 6,000 in English, 6 000 in French."""
        return self._localize(f"{value:,}")

    def decimal(self, value: float, digits: int) -> str:
        """A number with a fixed number of decimals."""
        return "-" if math.isnan(value) else self._localize(f"{value:,.{digits}f}")

    def share(self, value: float) -> str:
        """A share between 0 and 1, as a percentage."""
        return self.decimal(100 * value, 1) + self.percent_sign

    @property
    def percent_sign(self) -> str:
        return " %" if self.lang == "fr" else "%"

    def number(self, value: float, unit: str = "") -> str:
        """A value of the data, rounded to a readable precision, and its unit."""
        if math.isnan(value):
            return "-"
        size = abs(value)
        if float(value).is_integer():
            text = f"{value:,.0f}"
        elif size >= 1000:
            text = f"{value:,.1f}"
        elif size >= 0.01:
            text = f"{value:,.2f}"
        else:
            text = f"{value:.2g}"  # 0.00042: two significant digits
        text = self._localize(text)
        if not unit:
            return text
        if unit == "%":
            return text + self.percent_sign
        if unit in _CURRENCIES and self.lang == "en":
            return f"-{unit}{text[1:]}" if text.startswith("-") else f"{unit}{text}"
        return f"{text} {unit}"

    def day(self, value: date) -> str:
        """A date: 2026-12-31 in English, 31/12/2026 in French."""
        return value.strftime("%d/%m/%Y" if self.lang == "fr" else "%Y-%m-%d")

    def _localize(self, text: str) -> str:
        """1,234.5 -> 1 234,5 in French."""
        if self.lang != "fr":
            return text
        return text.replace(",", " ").replace(".", ",")


@cache
def load_templates(lang: str) -> dict[str, str]:
    """The templates of a language, as ``{"good_for.box": "...", ...}``."""
    path = files("chartrank") / "locales" / f"{lang}.yaml"
    sections = yaml.safe_load(path.read_text(encoding="utf-8"))
    return {
        f"{section}.{key}": text
        for section, templates in sections.items()
        for key, text in templates.items()
    }
