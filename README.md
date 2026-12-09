# PokéMarket

Toutes les extensions Pokémon TCG, leurs cartes en 14 langues et les produits scellés (boosters, displays, ETB…), avec les prix réels du marché (Cardmarket en €, TCGplayer en $).

**Site :** https://saucissonuwu.github.io/pokemarket/

## Ce que fait le site

- **Extensions :** liste de toutes les extensions avec leur date de sortie, la valeur du set complet et le prix du booster et de la display. Les nouvelles séries apparaissent toutes seules.
- **Cartes :** chaque extension est triée du prix le plus haut au plus bas. La fiche d'une carte montre ses prix Cardmarket et TCGplayer et sa courbe de prix jour par jour.
- **Marché :** les plus fortes hausses et baisses de prix, et les cartes les plus chères.
- **Produits scellés :** prix sur Cardmarket et sur TCGplayer (EN et Japon), comparés au prix de vente conseillé.
- **Mes classeurs :** tu y ranges tes cartes et tu vois la valeur totale, qui suit le marché. Les classeurs sont enregistrés dans ton navigateur, et tu peux les exporter ou les importer en fichier.

## Comment ça marche

Toutes les 6 h, GitHub Actions lance [`build.py`](build.py) (Python, sans dépendance). Le script :

1. télécharge les prix Cardmarket, TCGplayer et TCGdex ;
2. prépare les fichiers de `site/data/` ;
3. ajoute le point du jour à l'historique ;
4. publie le site sur GitHub Pages.

Pour lancer la mise à jour à la main : onglet **Actions**, puis **Mise à jour des prix et du site**, puis **Run workflow**.

### Sources des données

- [TCGdex](https://tcgdex.dev) : cartes, extensions et photos.
- [Cardmarket](https://www.cardmarket.com) : fichiers de prix publics.
- [TCGCSV](https://tcgcsv.com) : copie des prix de TCGplayer.

Les prix Cardmarket regroupent toutes les langues des cartes.

### Tester en local

```
python build.py --out site/data
python -m http.server -d site 8000
```

Ouvre ensuite http://localhost:8000.
