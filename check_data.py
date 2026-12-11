#!/usr/bin/env python3
"""Garde-fou avant mise en ligne : vérifie que site/data est complet.

Échoue (code 1) si games.json manque, si un jeu n'a pas ses extensions, ou si le nombre
de jeux ou de cartes baisse fortement par rapport au site en ligne. Dans ce cas le
workflow s'arrête avant le déploiement et l'ancienne version du site reste en ligne.

    python check_data.py --data site/data --live https://<compte>.github.io/<dépôt>/data
"""
import argparse
import json
import os
import sys
import urllib.request


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="site/data")
    ap.add_argument("--live", default="", help="URL des données en ligne, pour comparer")
    ap.add_argument("--tolerance", type=float, default=0.9, help="part minimale gardée (0.9 = 10 % de baisse max)")
    a = ap.parse_args()
    errors = []

    gpath = os.path.join(a.data, "games.json")
    if not os.path.exists(gpath):
        print(f"ERREUR : {gpath} absent. Lance d'abord une mise à jour complète.")
        return 1
    games = load(gpath)
    for g in games:
        if g.get("hidden"):
            continue
        if not os.path.exists(os.path.join(a.data, "g", g["id"], "sets.json")):
            errors.append(f"extensions manquantes pour {g['id']}")
    for f in ("catalog.json", "sets"):
        if not os.path.exists(os.path.join(a.data, f)):
            errors.append(f"{f} manquant (Pokémon)")

    cards = sum(g.get("cards", 0) for g in games)
    print(f"{len(games)} jeux, {cards} cartes")
    if a.live:
        try:
            req = urllib.request.Request(a.live.rstrip("/") + "/games.json", headers={"User-Agent": "Collectiverse-site/1.0"})
            live = json.load(urllib.request.urlopen(req, timeout=60))
            lcards = sum(g.get("cards", 0) for g in live)
            print(f"En ligne : {len(live)} jeux, {lcards} cartes")
            if len(games) < len(live) * a.tolerance:
                errors.append(f"nombre de jeux en forte baisse ({len(live)} -> {len(games)})")
            if cards < lcards * a.tolerance:
                errors.append(f"nombre de cartes en forte baisse ({lcards} -> {cards})")
        except Exception as e:
            print(f"(comparaison avec le site en ligne impossible : {e})")

    for e in errors:
        print("ERREUR :", e)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
