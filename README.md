# Collectiverse

Tout l'univers du collectionneur, au meilleur prix : cartes à collectionner, figurines, jeux vidéo et goodies.

Toutes les extensions, cartes et produits scellés (boosters, displays, ETB…) des jeux de cartes à collectionner, avec leur prix réel du marché. Les données sont mises à jour automatiquement toutes les 2 h.

**Site :** https://soukoumi.github.io/tcgmarket/

**Jeux :** Pokémon (14 langues, prix Cardmarket en € et TCGplayer en $), One Piece, Yu-Gi-Oh!, Magic, Disney Lorcana, Hatsune Miku (extensions Weiss Schwarz), Dragon Ball Super, Digimon, Gundam, Union Arena, hololive, Naruto, Riftbound, Star Wars Unlimited, Flesh and Blood, Weiss Schwarz, Pokémon Japon, Vanguard, Shadowverse, Final Fantasy, Palworld, Godzilla, Sorcery, Grand Archive.

## Ce que fait le site

- **Tous les jeux de cartes :** les jeux principaux plus tous les autres jeux présents sur TCGplayer (Force of Will, UniVersus, WIXOSS…), ajoutés automatiquement. Les cartes non cotées sont incluses (filtre « cotées / non cotées »). The Caster Chronicles est inclus avec ses noms et ses prix ; ses illustrations et images de produits sont masquées.
- **Cartes perso :** n'importe quelle carte absente des listes (Kayou, sport, wafer…) peut être ajoutée à un classeur avec sa photo, sa marque et un prix estimé.
- **Jeux vidéo :** promos des boutiques officielles (Steam, Epic, GOG, Humble, Fanatical… via CheapShark), promos Steam en €, jeux gratuits Epic, et liens de comparaison vers Allkeyshop, Instant Gaming, Eneba, Kinguin, G2A, CDKeys et les stores consoles.
- **Goodies :** porte-clés, tapis de souris et de jeu, tasses, peluches, posters, classeurs à cartes, protège-cartes, souris, casques… avec photos et prix (Solaris Japan, TCGplayer) et boutiques (dont AliExpress).
- **Pop Mart & blind box :** Labubu, Skullpanda, Molly, Hirono, Nommi, Sonny Angel, Smiski… avec les boutiques sûres et un avertissement sur les contrefaçons.
- **Figurines :** gammes haut de gamme (Prime 1, Tsume, Hot Toys, échelle 1/7, S.H.Figuarts, Nendoroid…) avec prix indicatifs et boutiques (Japon, France, occasion), et le catalogue Funko Pop! avec prix TCGplayer.
- **Extensions :** pour chaque jeu, la date de sortie de chaque extension, la valeur du set complet, le prix du booster et de la display, et les sorties à venir. Les nouvelles extensions apparaissent toutes seules.
- **Cartes :** les cartes sont triées du prix le plus haut au plus bas. La fiche d'une carte montre ses prix par version et son historique jour par jour.
- **Marché :** les cartes les plus chères, et les plus fortes hausses et baisses sur 1 jour et sur 7 jours.
- **Produits scellés :** les prix, comparés au prix de vente conseillé.
- **Mes classeurs :** des classeurs qui peuvent mélanger les jeux, avec leur valeur totale en € qui suit le marché et une courbe d'évolution. Ils sont enregistrés dans ton navigateur, et tu peux les exporter ou les importer en fichier.

## Comment ça marche

Toutes les 2 h, GitHub Actions ([`.github/workflows/update.yml`](.github/workflows/update.yml)) lance deux scripts Python, sans dépendance :

- [`build.py`](build.py) prépare Pokémon, à partir de TCGdex, de Cardmarket et de TCGCSV ;
- [`build_games.py`](build_games.py) prépare tous les autres jeux, à partir de TCGCSV.

Ils écrivent les fichiers de `site/data/` et ajoutent le point du jour à l'historique, puis le site est publié sur GitHub Pages.

Pour lancer la mise à jour à la main : onglet **Actions**, puis **Mise à jour des prix et du site**, puis **Run workflow**.

### Sources des données

- [TCGdex](https://tcgdex.dev) : les cartes Pokémon.
- [Cardmarket](https://www.cardmarket.com) : les fichiers de prix publics.
- [TCGCSV](https://tcgcsv.com) : une copie des données de TCGplayer pour tous les jeux.

Les images viennent des éditeurs, via TCGplayer. Certaines portent la mention « SAMPLE », par exemple chez One Piece.

### Tester en local

```
python build.py --out site/data
python build_games.py --out site/data
python -m http.server -d site 8000
```

Ouvre ensuite http://localhost:8000.

## Mises à jour partielles (sans tout reconstruire)

Le workflow « Mise à jour des prix et du site » a quatre modes (Actions → Run workflow) :

| Mode | Ce qu'il fait | Durée |
|---|---|---|
| `complet` | tout reconstruire (lancé aussi toutes les 2 h) | ~20-25 min |
| `site` | remet en ligne la page avec les données de la dernière mise à jour (choisi tout seul quand un push ne modifie que `site/…`) | ~2 min |
| `jeux` | reconstruit seulement les jeux listés (ex. `casterchronicles,lorcana`) et garde tous les autres | quelques min |
| `extras` | reconstruit jeux vidéo, figurines, goodies et créateurs | ~10 min |

Les données de chaque mise à jour réussie sont gardées dans le cache GitHub Actions et servent de point de départ aux modes partiels (sans cache, la mise à jour se fait en mode complet). Avant chaque mise en ligne, `check_data.py` vérifie que les données sont complètes et que le nombre de jeux et de cartes n'a pas chuté ; sinon rien n'est mis en ligne et l'ancienne version reste.

## Licences sans images

`NO_IMAGES` (dans `build_games.py` et `site/index.html`) liste les licences affichées avec les noms et les prix seulement : aucune illustration ni image de produit, ni lien vers des pages qui en montrent. The Caster Chronicles en fait partie.

## Catalogue des figurines

`site/config/figurines.json` décrit les licences et les styles (gamme, fourchette de prix, mot-clé de recherche, motif de reconnaissance). Ajouter une licence ou un style = ajouter une ligne, sans toucher au code. La section `securite` retire les produits explicites (`exclure`) et remplace la photo par un visuel neutre en cas de doute (`visuel_neutre`) ; `"images": false` sur une licence ou un style coupe toutes ses photos.

## Prix des jeux vidéo en euros

La fiche d'un jeu affiche les prix en dollars de CheapShark. Avec une clé gratuite **IsThereAnyDeal**, elle affiche aussi le prix en euros dans les 36 boutiques officielles suivies pour la France (Steam, Epic Games, GOG, Microsoft Store, Ubisoft, EA, Humble, Fanatical…), le moins cher en premier.

1. Crée un compte sur https://isthereanydeal.com, puis va sur https://isthereanydeal.com/apps/my/ et enregistre une application (« Register app »).
2. Copie la clé (« API key ») dans `site/config/jeux.json`, champ `itad_cle`.
3. Envoie le changement sur GitHub : il est en ligne en quelques minutes.

Les revendeurs de clés (Instant Gaming, Eneba, Kinguin, G2A…) n'ont pas de source de prix publique : ils restent en liens, avec le comparateur Allkeyshop.

## Jeux Nintendo, consoles, monnaies de jeux

- **Jeux Nintendo** : prix en euros de l'eShop Nintendo France (promos, populaires, nouveautés, à venir), récupérés à chaque mise à jour automatique (`vg/nintendo.json`).
- **Consoles** : liste dans `site/config/consoles.json` (à venir, actuelles, anciennes, prix de sortie). Ajouter une console = ajouter une ligne.
- **Monnaies & cartes cadeaux** : liste dans `site/config/monnaies.json` (Robux, V-Bucks, Valorant Points, cartes Steam…), avec le site officiel, les boutiques à comparer et une astuce pour payer moins cher.
