# Apparence et thème

Tous les graphiques de ChartRank sont dessinés avec le même template Plotly,
`chartrank`. Il fixe :

- une police présente sur tous les systèmes ;
- des grilles légères et des marges ;
- une palette que les personnes daltoniennes distinguent.

Vous pouvez partager les graphiques sans les retoucher.

## La palette

Les couleurs viennent de la palette d'Okabe-Ito, conçue pour rester
distinctes quelle que soit la vision des couleurs : bleu `#0072B2`, orange
`#E69F00`, vert bleuté `#009E73`, vermillon `#D55E00`, violet rosé `#CC79A7`,
bleu ciel `#56B4E9` et jaune `#F0E442`. Le jaune se voit mal sur fond blanc :
il vient en dernier.

Les couleurs du texte ont un contraste d'au moins 4,5:1 avec le fond blanc
(niveau AA des WCAG). Les effectifs d'une carte de chaleur vont du bleu clair
au bleu foncé : plus il y en a, plus c'est foncé. Le graphique recommandé (★)
a une bordure orange dans `g.show()`.

## Titres, axes et libellés depuis le dictionnaire de données

Un [dictionnaire de données](getting-started.md) donne des noms lisibles aux
colonnes et à leurs valeurs codées :

```python
d = {
    "columns": {
        "Fare": {"description": "Prix du billet", "unit": "£"},
        "Pclass": {"description": "Classe", "labels": {1: "1re", 2: "2e", 3: "3e"}},
    }
}
g = cr.suggest(titanic, x="Pclass", y="Fare", intent="compare", dictionary=d, lang="fr")
g.best.title  # '★ Boîte à moustaches : Prix du billet (£) par Classe (échelle log)'
```

- **Les axes, les légendes et les infobulles** affichent la description et
  l'unité.
- **Les valeurs codées** affichent leur libellé (« 1re », « 2e », « 3e »),
  dans l'ordre des valeurs (1, 2, 3), pas dans l'ordre alphabétique.
- **Les valeurs d'une cible** restent telles quelles sur les graphiques de
  taux de `rank()`, parce que le taux est calculé sur elles.

Avec `lang="fr"`, les titres et les mots des axes (« effectif », « densité »…)
sont en français.

## Les cartes de `g.show()`

`g.show()` affiche une carte par graphique, deux par ligne :

- le titre, avec ★ pour la recommandation ;
- le graphique ;
- ce pour quoi il est bon et quand l'éviter, avec les chiffres de vos données ;
- les notes des règles de garde, en italique (« 177 lignes sans Age
  exclues », « Fare en échelle log »).

Les cartes fonctionnent dans Jupyter, VS Code et Colab, sans widget :
plotly.js est intégré une seule fois, sans appel réseau. Dans un notebook,
`g.best` seul s'affiche aussi comme une carte. Chaque graphique a un texte
alternatif pour les lecteurs d'écran.

## Choisir un autre thème

```python
cr.set_theme("plotly_white")  # n'importe quel template Plotly, par son nom
cr.set_theme(mon_template)  # ou un plotly.graph_objects.layout.Template
cr.set_theme()  # retour à l'apparence de ChartRank
```

Le thème s'applique aux graphiques dessinés ensuite ; ceux déjà dessinés
gardent le leur. Une faute de frappe reçoit une suggestion :
`cr.set_theme("plotly_whit")` demande « Did you mean 'plotly_white'? ».

`.figure` reste une vraie figure Plotly : vous pouvez aussi changer un seul
graphique, `g.best.figure.update_layout(template="simple_white")`.

Le template `chartrank` est enregistré dans `plotly.io.templates` mais ne
devient jamais le template par défaut de Plotly : vos autres figures ne
changent pas.
