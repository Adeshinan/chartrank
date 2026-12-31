# Look and theme

Every chart of ChartRank is drawn with the same Plotly template, `chartrank`.
It sets:

- a font that every system has;
- light grids and margins;
- a palette that people with a colour vision deficiency can tell apart.

You can share the charts without retouching them.

## The palette

The colours come from the Okabe-Ito palette, made to stay distinct with any
colour vision: blue `#0072B2`, orange `#E69F00`, bluish green `#009E73`,
vermillion `#D55E00`, reddish purple `#CC79A7`, sky blue `#56B4E9` and
yellow `#F0E442`. Yellow is hard to see on white, so it comes last.

The text colours have a contrast of at least 4.5:1 with the white background
(WCAG level AA). Counts on a heatmap go from light to dark blue: more is
darker. The recommended chart (★) has an orange border in `g.show()`.

## Titles, axes and labels from the data dictionary

A [data dictionary](getting-started.md) gives readable names to the columns
and to their coded values:

```python
d = {
    "columns": {
        "Fare": {"description": "Ticket price", "unit": "£"},
        "Pclass": {"description": "Class", "labels": {1: "1st", 2: "2nd", 3: "3rd"}},
    }
}
g = cr.suggest(titanic, x="Pclass", y="Fare", intent="compare", dictionary=d)
g.best.title  # '★ Box plot: Ticket price (£) by Class (log scale)'
```

- **Axes, legends and hover texts** show the description and the unit.
- **Coded values** show their labels ("1st", "2nd", "3rd"), in the order of
  the values (1, 2, 3), not in alphabetical order.
- **The values of a target** stay as they are on the rate charts of `rank()`,
  because the rate is computed on them.

With `lang="fr"`, the chart titles and the axis words ("count", "density"...)
are in French: `★ Boîte à moustaches : Fare par Pclass`.

## Cards of `g.show()`

`g.show()` displays one card per chart, two per row:

- the title, with ★ for the recommendation;
- the chart;
- what it is good for and when to avoid it, with the numbers of your data;
- the notes of the guard rules, in italics ("177 rows without Age left out",
  "Fare on a log scale").

The cards work in Jupyter, VS Code and Colab, without any widget: plotly.js
is embedded once, with no network call. In a notebook, `g.best` alone is also
shown as a card. Each chart has a text alternative for screen readers.

## Choose another theme

```python
cr.set_theme("plotly_white")  # any Plotly template, by name
cr.set_theme(my_template)  # or a plotly.graph_objects.layout.Template
cr.set_theme()  # back to ChartRank's look
```

The theme applies to the charts drawn afterwards; the charts already drawn
keep theirs. A typo gets a suggestion: `cr.set_theme("plotly_whit")` asks
"Did you mean 'plotly_white'?".

`.figure` stays a real Plotly figure, so you can also change one chart only:
`g.best.figure.update_layout(template="simple_white")`.

The `chartrank` template is registered in `plotly.io.templates` but never
becomes Plotly's default: your other figures are left alone.
