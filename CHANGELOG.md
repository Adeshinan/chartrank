# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Common look (EF-55, ENF-10): every chart uses the Plotly template
  `chartrank` (light grids, readable fonts, the Okabe-Ito palette for colour
  vision deficiencies, text contrast of at least 4.5:1). The template is
  registered in `plotly.io.templates` without becoming Plotly's default.
- `cr.set_theme("plotly_white")` draws the next charts with another Plotly
  template (a name or a `Template`); `cr.set_theme()` comes back to
  ChartRank's. A misspelt name gets a suggestion.
- Titles and axes from the data dictionary: "Ticket price (£)" instead of
  "Fare", and the labels of coded values ("1st", "2nd", "3rd") kept in the
  order of the values.
- Chart titles and axis words ("count", "density"...) in French with
  `lang="fr"`.
- Cards in `g.show()` (EF-52): title with ★, chart, "good for / avoid if"
  with the numbers of the data, then the notes of the guard rules; the ★ card
  has an accent border, each chart a text alternative for screen readers. In
  a notebook, a chart alone (`g.best`) is shown as a card too.

- `cr.rank(df)` without a target (EF-67): ranks the columns by visual
  interest. `r.scores` has `variable`, `score` (0 to 1) and `reason` in plain
  words ("skewed (skewness 4.8), 13.0% extreme values", "77.1% missing").
  The score combines four documented parts (`INTEREST`): skewness and share
  of extreme values for numbers, imbalance for categories, missing values
  for every column, as `1 - (1 - a)(1 - b)...`. `r["Fare"]` is the ★
  distribution chart of the column. Identifiers and free text are left out
  and listed in `warnings`. `task=` without a target is refused.
- `rank()` tested on three datasets (acceptance criterion 12.2): Titanic
  (binary: Sex and Pclass first), penguins (multiclass: the four body
  measures before island, sex and year) and tips (regression: total_bill
  first); a leak column added on purpose is flagged in each one.
- Charts of `cr.rank()` (EF-63, EF-64, EF-66): `r["Sex"]` or `r[0]` is the
  ★ chart of that column against the target, from the same recommender as
  `suggest()` (intent `compare` for a class target, `relationship` for a
  numeric one, guard rules included), drawn once and returned as the same
  object afterwards. Its `.why` is one sentence with the numbers of the
  data: the share of a class in the groups where it is the highest and the
  lowest, the highest and the lowest median, or whether the target tends to
  rise or fall; in English or French, never a claim of causality.
  `r.show(top=5)` displays the charts of the first columns with their
  sentence. Against a binary target, a category is drawn as the rate of the
  positive class in each group, with the size of each group (`bar_rate`,
  only proposed by `rank()`).
- `cr.rank(df, target=)` (EF-60, EF-65, EF-68): ranks every column by the
  strength of its association with the target. Returns a `Ranking` with
  `task`, `scores` (DataFrame sorted from the strongest: `variable`,
  `measure`, `strength`, `n`), `warnings` and `note`. Identifiers, free
  text, empty and constant columns, and columns marked `role: ignore`, are
  left out and listed in `warnings`; a strength of 0.95 or more is flagged
  as a probable data leak. The note recalls that an association is not the
  importance of a variable in a model, and points to FitRank. Options:
  `task=`, `top=`, `dictionary=`, `lang=`.
- Target analysis, first part (`chartrank.target`, EF-61, EF-62):
  `detect_task(df, target)` says whether the target is `binary`,
  `multiclass` (up to 20 whole-number classes, or categories) or
  `regression`, the vocabulary of FitRank; `task=` forces it and is checked
  against the values. `association(df, x, target)` returns
  `(measure, value, n)` with a measure between 0 and 1 suited to the types:
  Cramér's V (categories), correlation ratio η (categories and a number) or
  absolute Spearman correlation (two numbers; dates count as numbers). V and
  η are bias-corrected so that columns with many categories do not look
  associated by chance. Rows with a missing value are left out and counted.
- Explanations with your own numbers (`explain.py`, EF-40 to EF-44):
  `chart.why` says what each chart is good for, when to avoid it, when the
  mean is misleading and which groups are fragile; `cr.explain(g)` says why
  the ★ comes before the next chart.
- `lang="en"` or `lang="fr"` in `suggest()` and `recommend()`: language of the
  explanations and notes, with the number formats of that language. Sentences
  are templates in `locales/en.yaml` and `locales/fr.yaml`, filled with
  computed values. Chart titles stay in English for now.
- Explanations use the descriptions, units and labels of the data dictionary.
- Guard rules (`guards.py`, EF-30 to EF-35), applied in a fixed order to the
  charts of each intent: `forbidden` (no 3D, double axis, donut over 5
  slices), `top_n` (top 10 + "Other"), `natural_order` (declared order, days
  and months in English or French, numbers; otherwise by frequency),
  `skewed_log` (log scale for skewness > 2 without negative values and at
  most 5 % of zeros, never on bars; box first in `compare`), `overplotting`
  (over 5,000 points: 2D histogram ★, transparent scatter), `small_n` (under
  30 rows: strip plot ★), `imbalanced` (caution and group sizes when a group
  holds under 5 % of the rows), `missing_note` (rows left out are counted).
- `ChartSpec.notes` (shown under each chart in `g.show()`), `ChartSpec.cautions`
  (for the "avoid if" explanations), `ChartSpec.get()`, `add_transform()`,
  `add_note()`, `add_caution()`; `Chart.notes`; "(log scale)" in titles.
- The golden test is now blocking: the ★ must match the human choice in at
  least 70 % of the 30 reference pairs (currently 83 %).

### Changed

- `ChartSpec.transforms` holds tuples such as `("log", "y")` or
  `("top_n", "x", 10)`. Text categories are drawn by frequency, the most
  frequent first (EF-33). The donut limit moved from the catalog to the
  `forbidden` guard rule.
- One-variable charts (section 6.1): `suggest(df, x)` and `recommend(df, x)`.
  Numbers: histogram, box, violin, density curve, ECDF. Categories: sorted
  bars, 100 % bar, donut (composition only, at most 5 slices, never ★).
  More than 10 categories: top 10 bars + "Other", treemap. Ordinal: bars in
  natural order, cumulative bars. Boolean: 100 % bar, two bars, donut.
  Dates: count per period (line, bars).
- `intent` is optional: without it, charts are grouped by intent, at most 2
  per intent, with no chart repeated (EF-24); `g.show()` and `repr(g)` show a
  title per group (`Gallery.grouped`).
- Clear errors for one column: impossible intent (lists the possible ones),
  identifier or free text.
- Data dictionary (`dictionary=` in `profile()`, `suggest()` and
  `recommend()`): a YAML file or a dict with a `columns` section giving, per
  column, `description`, `unit`, `type`, `order`, `labels` and `role` (`id` or
  `ignore`). It is checked with clear messages (unknown key, type or role,
  column absent from the data with a "Did you mean" suggestion, `order` that
  misses values). Type priority: `types=` > dictionary > detection. New
  `Dictionary` and `ColumnInfo` classes, `Profile.dictionary`, and an example
  in `examples/titanic_dict.yaml`.
- `profile()`, `suggest()` and `recommend()` accept the path of a CSV, Excel or
  Parquet file as well as a DataFrame. CSV separator (`,` or `;`) and encoding
  (UTF-8 or Windows-1252) are detected. New extras: `[excel]`, `[parquet]`.
- Text columns holding numbers ("1 200,50", "1,200.50"), dates ("14/12/2026")
  or yes/no answers ("Oui"/"Non", "Yes"/"No") are read as such when at least
  95 % of their values can be read; the user's data is never modified.
- New profile indicators: share of extreme values (1.5 × IQR rule), most
  frequent value and its share, and a note on how each column was read.
- `profile(types=...)` forces a column's type; `profile(thresholds=...)`
  changes detection thresholds. Unknown names get a "Did you mean" suggestion.

- `profile(df)` now reports the semantic type of each column (`id`, `boolean`,
  `date`, `ordinal`, `discrete`, `continuous`, `category`, `high_cardinality`,
  `text`, `empty`, `constant`) and the skewness of numeric columns.
- `detect_type(series, thresholds=)` and the `THRESHOLDS` dictionary of
  detection thresholds.
- `ChartSpec`: frozen, hashable, engine-independent description of a chart.
- Chart catalog for two variables (7 rows of section 6.2), with plot types
  (`numeric`, `category`, `boolean`, `date`); a discrete column with at most
  10 values is drawn as a category.
- `recommend(df, x, y, intent)`: ranked charts, ★ first; swaps x and y when
  only the reverse order exists; clear errors with suggestions for unknown
  columns or intents, and the list of possible intents (EF-25).
- `suggest(df, x, y, intent)` returns a `Gallery`: `g.show()` (grid of charts,
  ★ first, no widget), `g.best`, `g[i]`, `len(g)`; each `Chart` has a real
  Plotly `.figure`, drawn on first use.
- Plotly renderer for the 20 chart kinds of the two-variable catalog
  (prototype look, theme in a later version).
- `examples/prototype.ipynb`: 14 pairs on Titanic, Palmer penguins and a
  sales series.

- Golden pairs (`tests/golden/`): 30 reference pairs on Titanic, Palmer
  penguins, tips and a sales series; a booklet generator for the human test
  (charts shuffled, without the ★) and an agreement report.

### Changed

- `profile()` returns a `Profile` object instead of a DataFrame: `p["Fare"]`
  gives a `ColumnProfile`, `p.to_frame()` the table (one row per column); in
  notebooks it is still displayed as a table.
- Chart kind `hexbin` renamed `density_heatmap` (Plotly has no native
  hexbin); numeric × boolean overlaid histograms renamed `histogram_by_class`.
- Median bars show the interquartile range (no random resampling).
- Catalog order adjusted after the golden test (★ agreement 53 % → 83 %):
  density curves before overlaid histograms, line + rolling mean before the
  raw line, rate by bin before box plots for a numeric × boolean pair.

### Fixed

- Box, violin and strip plots now show categories in their natural order
  (1, 2, 3) instead of their order of appearance in the data.

## [0.1.0] - 2026-11-15

Early preview to reserve the name on PyPI. Not ready for use.

### Added

- `profile(df)`: minimal column profile (dtype, share of missing values,
  number of distinct values).
- Package structure (`src/` layout, hatchling build, empty modules).
- Community files: README (EN/FR), license, contributing guide, code of conduct,
  issue templates.
- Continuous integration (GitHub Actions): ruff, mypy, and pytest with coverage
  ≥ 85 % on Python 3.11 to 3.14 (Linux) and 3.11 (Windows, macOS), with
  network access disabled during tests.
- Documentation skeleton (MkDocs Material, English and French) published to
  GitHub Pages; new `[docs]` extra.
- Release workflow: a `v*` tag publishes to PyPI with Trusted Publishing;
  a manual run publishes to TestPyPI.

[Unreleased]: https://github.com/Adeshinan/chartrank/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/Adeshinan/chartrank/releases/tag/v0.1.0
