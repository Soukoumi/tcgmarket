#!/usr/bin/env python3
"""TCG Market — données de tous les jeux de cartes (hors Pokémon multilingue, voir build.py).

Source : TCGCSV, copie quotidienne de TCGplayer (USD) : extensions, cartes, photos, produits scellés, prix.
Lancé toutes les 6 h par GitHub Actions. L'historique des prix de la veille est relu depuis le site (--prev).

Fichiers écrits (dans --out, en général site/data) :
  games.json                    liste des jeux
  g/<jeu>/sets.json             extensions (date, valeur, booster, display, carte phare)
  g/<jeu>/s/<groupe>.json       cartes et produits scellés d'une extension, avec leurs prix
  g/<jeu>/idx.json              index de recherche
  g/<jeu>/movers.json           plus chères, plus fortes hausses / baisses
  h/<jeu>/<n>.json              historique jour par jour (produits à 3 $ et plus)
"""
import argparse
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from build import Store, jget, log, pmap

TCGCSV = "https://tcgcsv.com/tcgplayer"
# id, catégorie TCGplayer, nom affiché, filtre sur le nom des extensions, couleur
GAMES = [
    ("onepiece", 68, "One Piece", None, "#d62828"),
    ("yugioh", 2, "Yu-Gi-Oh!", None, "#7b3fc4"),
    ("magic", 1, "Magic: The Gathering", None, "#b5651d"),
    ("lorcana", 71, "Disney Lorcana", None, "#2d6cdf"),
    ("miku", 20, "Hatsune Miku", r"miku", "#39c5bb"),
    ("dbfw", 80, "Dragon Ball Super Fusion World", None, "#f77f00"),
    ("dbs", 27, "Dragon Ball Super Masters", None, "#e85d04"),
    ("digimon", 63, "Digimon", None, "#1f8a99"),
    ("gundam", 86, "Gundam", None, "#3a5a98"),
    ("unionarena", 81, "Union Arena", None, "#c2336f"),
    ("hololive", 87, "hololive", None, "#33aaff"),
    ("naruto", 93, "Naruto", None, "#ff7b00"),
    ("riftbound", 89, "Riftbound (League of Legends)", None, "#0f9d8a"),
    ("swu", 79, "Star Wars Unlimited", None, "#555f7a"),
    ("fab", 62, "Flesh and Blood", None, "#a4161a"),
    ("weiss", 20, "Weiss Schwarz", None, "#444b5e"),
    ("pokemonjp", 85, "Pokémon (Japon)", None, "#ffcb05"),
    ("vanguard", 16, "Cardfight!! Vanguard", None, "#2f9e5b"),
    ("shadowverse", 73, "Shadowverse Evolve", None, "#6d597a"),
    ("fftcg", 24, "Final Fantasy TCG", None, "#4361ee"),
    ("palworld", 91, "Palworld", None, "#4cc9f0"),
    ("casterchronicles", 37, "The Caster Chronicles", None, "#b8312f"),
    ("godzilla", 88, "Godzilla", None, "#2b9348"),
    ("sorcery", 77, "Sorcery: Contested Realm", None, "#9c6644"),
    ("grandarchive", 74, "Grand Archive", None, "#8d99ae"),
    ("funko", 29, "Funko Pop!", None, "#6a4c93"),   # page Figurines (pas dans la liste des jeux)
]
HIDDEN = {"funko"}
# catégories TCGplayer qui ne sont pas des jeux de cartes (accessoires, figurines, jeux de plateau, BD…)
NOT_CARDS = {3, 4, 5, 6, 8, 9, 11, 12, 14, 15, 18, 22, 29, 31, 32, 33, 34, 35, 39, 40, 41, 42, 43, 44, 45, 46,
             49, 50, 51, 52, 56, 69, 70, 82,
             }  # The Caster Chronicles est inclus avec ses illustrations masquées
# licences affichées sans aucune illustration ni image de produit : noms et prix seulement
NO_IMAGES = {"casterchronicles"}
PALETTE = ["#b8312f", "#2d6cdf", "#2f9e5b", "#7b3fc4", "#d97a10", "#1f8a99", "#c2336f", "#5a6a8a", "#8a5a2b", "#3a7d44"]
NSHARD = 256
HIST_MIN = 3.0          # historique gardé pour les produits valant au moins 3 $
DAILY_DAYS = 90         # au-delà : un point par semaine
MOVER_MINS = (1, 5, 20, 50, 100)


def all_games():
    """Jeux connus + tout autre jeu de cartes présent sur TCGplayer (les nouveaux jeux apparaissent seuls)."""
    games = [(*g, True) for g in GAMES]
    known = {g[1] for g in GAMES}
    try:
        cats = jget(f"{TCGCSV}/categories")["results"]
    except Exception as e:
        log("catégories TCGplayer erreur :", e)
        return games
    for c in cats:
        cid = c["categoryId"]
        if cid in known or cid in NOT_CARDS:
            continue
        name = re.sub(r"\s*(TCG|CCG|Trading Card Game|OFFICIAL CARD GAME)$", "", c.get("displayName") or c["name"], flags=re.I).strip()
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or f"cat{cid}"
        games.append((slug, cid, name, None, PALETTE[cid % len(PALETTE)], False))
    return games


def main_price(prices):
    """Prix de référence d'une carte : la plus chère de ses versions (market, sinon médian)."""
    best = None
    for low, mid, market, high in prices.values():
        v = market if market is not None else mid
        if v is not None and (best is None or v > best):
            best = v
    return best


def base_price(prices):
    """Version la moins chère : sert à la valeur du set complet."""
    vals = [m if m is not None else d for _, d, m, _ in prices.values() if (m if m is not None else d) is not None]
    return min(vals) if vals else None


def fetch_category(cat):
    groups = jget(f"{TCGCSV}/{cat}/groups")["results"]

    def one(gr):
        gid = gr["groupId"]
        try:
            prods = jget(f"{TCGCSV}/{cat}/{gid}/products")["results"]
            prices = jget(f"{TCGCSV}/{cat}/{gid}/prices")["results"]
        except Exception:
            return gid, None
        pm = {}
        for p in prices:
            pm.setdefault(p["productId"], {})[p.get("subTypeName") or "Normal"] = [
                p.get("lowPrice"), p.get("midPrice"), p.get("marketPrice"), p.get("highPrice")]
        cards, sealed = [], []
        for p in prods:
            ext = {e["name"]: e["value"] for e in (p.get("extendedData") or [])}
            pr = pm.get(p["productId"], {})
            if "Number" in ext or "Rarity" in ext:
                cards.append([p["productId"], p["name"], ext.get("Number") or "", ext.get("Rarity") or "", pr])
            else:
                sealed.append([p["productId"], p["name"], pr])
        return gid, {"cards": cards, "sealed": sealed}
    data = dict(pmap(one, groups, 8))
    return groups, data


def pubdate(gr):
    """Date de sortie ; TCGplayer met l'heure de génération du fichier quand il n'en a pas (…T20:00:05.78Z)."""
    p = gr.get("publishedOn") or ""
    return p[:10] if p.endswith("T00:00:00") else ""


def thin(h, today):
    cut = (today - timedelta(days=DAILY_DAYS)).strftime("%Y-%m-%d")
    return [x for x in h if x[0] >= cut or datetime.strptime(x[0], "%Y-%m-%d").weekday() == 0]


def at_or_before(h, day):
    best = None
    for d, v in h:
        if d <= day:
            best = v
    return best


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site/data")
    ap.add_argument("--prev", default="")
    ap.add_argument("--only", default="", help="test : ids de jeux séparés par des virgules")
    a = ap.parse_args()
    store = Store(a.out, a.prev)
    only = set(filter(None, a.only.split(",")))
    games = [g for g in all_games() if not only or g[0] in only]
    now = datetime.now(timezone.utc)
    today = now.strftime("%Y-%m-%d")
    t0 = time.time()

    cats = {}
    for cat in sorted({g[1] for g in games}):
        try:
            cats[cat] = fetch_category(cat)
            ok = sum(1 for v in cats[cat][1].values() if v)
            log(f"TCGplayer cat {cat} : {ok}/{len(cats[cat][0])} extensions")
        except Exception as e:
            log(f"TCGplayer cat {cat} erreur : {e}")

    summary = []
    for gid_, cat, name, filt, color, main_game in games:
        if cat not in cats:
            old = next((x for x in store.previous("games.json", []) if x["id"] == gid_), None)
            if old:
                summary.append(old)
            continue
        groups, data = cats[cat]
        rx = re.compile(filt, re.I) if filt else None
        groups = [g for g in groups if not rx or rx.search(g["name"])]
        if not groups:
            continue
        sets, idx, ncards = [], [], 0
        current = {}  # "pid|version" -> prix (pour l'historique)
        meta = {}     # pid -> (nom, extension, groupe, est_carte)
        for gr in groups:
            gid = gr["groupId"]
            d = data.get(gr["groupId"])
            if d is None:  # source indisponible : on garde la version de la veille
                d0 = store.previous(f"g/{gid_}/s/{gid}.json", None)
                if not d0:
                    continue
                d = {"cards": d0["cards"], "sealed": d0["sealed"]}
            store.write(f"g/{gid_}/s/{gid}.json", {"id": gid, "name": gr["name"], "date": pubdate(gr), **d})
            value, priced, top, topv = 0.0, 0, None, -1
            for pid, nm, num, rar, pr in d["cards"]:
                mp, bp = main_price(pr), base_price(pr)
                if bp is not None:
                    value += bp
                    priced += 1
                if mp is not None and mp > topv:
                    top, topv = pid, mp
                idx.append([pid, nm, gid, num, mp])
                meta[pid] = (nm, gr["name"], gid, 1)
                for sub, (lo, mi, ma, hi) in pr.items():
                    v = ma if ma is not None else mi
                    if v is not None:
                        current[f"{pid}|{sub}"] = v
            booster = box = None
            for pid, nm, pr in sorted(d["sealed"], key=lambda x: len(x[1])):
                meta[pid] = (nm, gr["name"], gid, 0)
                mp = main_price(pr)
                if mp is None:
                    continue
                for sub, (lo, mi, ma, hi) in pr.items():
                    v = ma if ma is not None else mi
                    if v is not None:
                        current[f"{pid}|{sub}"] = v
                n = nm.lower()
                if re.search(r"case|bundle|sleeved|blister|\d+\s*x\b|lot of", n):
                    continue
                if box is None and re.search(r"booster (box|display)|display box", n):
                    box = mp
                elif booster is None and re.search(r"booster pack|\bpack\b|booster$", n):
                    booster = mp
            if top is None:  # rien de coté (extension à venir) : on montre la display ou la 1re carte
                boxes = [p for p in d["sealed"] if re.search(r"booster (box|display)", p[1], re.I)]
                top = (boxes or d["sealed"] or d["cards"] or [[None]])[0][0]
            ncards += len(d["cards"])
            sets.append({"id": gid, "name": gr["name"], "abbr": gr.get("abbreviation"),
                         "date": pubdate(gr), "cards": len(d["cards"]),
                         "sealed": len(d["sealed"]), "value": round(value, 2), "priced": priced,
                         "booster": booster, "box": box, "top": None if gid_ in NO_IMAGES else top, "topv": topv if topv >= 0 else None})
        sets.sort(key=lambda s: s["date"], reverse=True)
        store.write(f"g/{gid_}/sets.json", sets)
        store.write(f"g/{gid_}/idx.json", idx)

        # ---- historique (réparti en petits fichiers) et mouvements de prix
        shards = pmap(lambda i: store.previous(f"h/{gid_}/{i}.json", {}), range(NSHARD), 24)
        for key, v in current.items():
            pid = int(key.split("|")[0])
            sh = shards[pid % NSHARD]
            h = sh.get(key)
            if h is None and v < HIST_MIN:
                continue
            h = [x for x in (h or []) if x[0] != today]
            h.append([today, v])
            sh[key] = thin(sorted(h), now)
        for i, sh in enumerate(shards):
            store.write(f"h/{gid_}/{i}.json", sh)

        d1 = (now - timedelta(days=1)).strftime("%Y-%m-%d")
        d7 = (now - timedelta(days=7)).strftime("%Y-%m-%d")
        rows1, rows7 = [], []
        for sh in shards:
            for key, h in sh.items():
                pid, sub = key.split("|", 1)
                pid = int(pid)
                if pid not in meta or not h or h[-1][0] != today:
                    continue
                cur = h[-1][1]
                nm, setname, gid, iscard = meta[pid]
                for day, rows in ((d1, rows1), (d7, rows7)):
                    ref = at_or_before(h[:-1], day)
                    if ref:
                        rows.append({"pid": pid, "gid": gid, "name": nm, "set": setname, "sub": sub, "card": iscard,
                                     "cur": cur, "ref": ref, "chg": round((cur - ref) / ref * 100, 2)})
        mv = {"top": [], "w": {}}
        tops = sorted(((c[4], c[0], c[1], c[2]) for c in idx if c[4]), reverse=True)[:100]
        mv["top"] = [{"pid": pid, "gid": g, "name": nm, "set": meta[pid][1], "cur": v, "card": 1} for v, pid, nm, g in tops]
        for win, rows in (("1", rows1), ("7", rows7)):
            mv["w"][win] = {}
            for mn in MOVER_MINS:
                r = sorted((x for x in rows if x["cur"] >= mn and x["ref"] >= mn), key=lambda x: x["chg"])
                mv["w"][win][str(mn)] = {"up": r[::-1][:60], "down": r[:60], "count": len(r)}
        store.write(f"g/{gid_}/movers.json", mv)

        latest = next((s for s in sets if s["date"] and s["date"] <= today and s["cards"]), sets[0] if sets else None)
        summary.append({"id": gid_, "cat": cat, "name": name, "color": color, "main": main_game, "hidden": gid_ in HIDDEN, "noimg": gid_ in NO_IMAGES, "sets": len(sets), "cards": ncards,
                        "latest": {"id": latest["id"], "name": latest["name"], "date": latest["date"], "top": latest["top"]} if latest else None,
                        "upcoming": [{"id": s["id"], "name": s["name"], "date": s["date"]} for s in sets if s["date"] > today][-5:],
                        "built": now.isoformat(timespec="seconds")})
        log(f"{name} : {len(sets)} extensions, {ncards} cartes")

    if only:  # test : on garde les autres jeux de la veille
        prev = [x for x in store.previous("games.json", []) if x["id"] not in only]
        summary = prev + summary
    order = {g[0]: i for i, g in enumerate(GAMES)}
    summary.sort(key=lambda x: (order.get(x["id"], 99), -x["cards"]))
    store.write("games.json", summary)
    log(f"Terminé en {int(time.time() - t0)} s")


if __name__ == "__main__":
    sys.exit(main())
