#!/usr/bin/env python3
"""PokéMarket — prépare les données du site (GitHub Pages), sans aucune dépendance.

Lancé automatiquement par GitHub Actions toutes les 6 h (voir .github/workflows/update.yml) :
  * Cardmarket : fichiers publics « price guide » (EUR) — cartes et produits scellés
  * TCGCSV     : miroir quotidien de TCGplayer (USD) — produits scellés EN/JP et prix des cartes
  * TCGdex     : extensions, cartes, raretés et photos en 14 langues

Les données de la veille (historique des prix, correspondances des cartes, dates de première
apparition) sont relues depuis le site en ligne (--prev), puis complétées.

Usage :  python build.py --out site/data --prev https://<user>.github.io/<repo>/data
"""
import argparse
import gzip
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

TCGDEX = "https://api.tcgdex.net/v2"
CM_BASE = "https://downloads.s3.cardmarket.com/productCatalog"
TCGCSV = "https://tcgcsv.com/tcgplayer"
UA = {"User-Agent": "PokeMarket-site/1.0", "Accept-Encoding": "gzip"}
LANGS = ["en", "fr", "de", "it", "es", "pt", "nl", "pl", "ja", "ko", "zh-tw", "zh-cn", "id", "th"]
FIELDS = ("avg", "low", "trend", "avg1", "avg7", "avg30", "trend-holo", "avg-holo", "low-holo")
CARD_CM = ("trend", "avg", "low", "avg1", "avg7", "avg30", "trend-holo", "avg-holo")
NSHARD = 1024
MOVER_MINS = (1, 5, 20, 50, 100)
HIST_DAYS = 400
q = urllib.parse.quote


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ---------------------------------------------------------------- HTTP
def http(url, timeout=90, tries=4, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers={**UA, **(headers or {})})
    for i in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
            break
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and i < tries - 1:
                time.sleep(3 * (i + 1))
                continue
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if i < tries - 1:
                time.sleep(3 * (i + 1))
                continue
            raise
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    return raw


def jget(url, **kw):
    return json.loads(http(url, **kw).decode("utf-8"))


def pmap(fn, items, n=12):
    with ThreadPoolExecutor(n) as ex:
        return list(ex.map(fn, items))


def norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


# ---------------------------------------------------------------- lecture / écriture
class Store:
    def __init__(self, out, prev):
        self.out, self.prev = out, prev
        os.makedirs(out, exist_ok=True)

    def write(self, name, obj):
        path = os.path.join(self.out, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, path)

    def previous(self, name, default):
        """Donnée de la veille : site en ligne (URL) ou dossier local."""
        src = self.prev or self.out
        try:
            if src.startswith("http"):
                return jget(f"{src.rstrip('/')}/{name}", tries=2, timeout=60)
            with open(os.path.join(src, name), encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default


# ---------------------------------------------------------------- étapes
def fx():
    for url in ("https://api.frankfurter.dev/v1/latest?from=EUR&to=USD",
                "https://api.frankfurter.app/latest?from=EUR&to=USD"):
        try:
            d = jget(url, tries=2)
            return {"EURUSD": d["rates"]["USD"], "date": d.get("date")}
        except Exception:
            pass
    return {"EURUSD": 1.08, "date": None, "fallback": True}


def cardmarket():
    log("Cardmarket : téléchargement des fichiers de prix…")
    pg = jget(f"{CM_BASE}/priceGuide/price_guide_6.json", timeout=240)
    ns = jget(f"{CM_BASE}/productList/products_nonsingles_6.json", timeout=240)
    sg = jget(f"{CM_BASE}/productList/products_singles_6.json", timeout=240)
    prices = {p["idProduct"]: tuple(p.get(k) for k in FIELDS) for p in pg["priceGuides"]}
    singles = {p["idProduct"]: (p["name"], p["idExpansion"]) for p in sg["products"]}
    sealed = [{"id": p["idProduct"], "name": p["name"], "cat": p["categoryName"].replace("Pokémon ", ""),
               "exp": p["idExpansion"], "added": (p.get("dateAdded") or "")[:10]} for p in ns["products"]]
    exp_names = {}
    for p in sorted(sealed, key=lambda x: len(x["name"])):
        if p["cat"] == "Booster" and p["exp"] not in exp_names:
            exp_names[p["exp"]] = re.sub(r"\s+Booster.*$", "", p["name"])
    exp_stats = {}
    for pid, (_, exp) in singles.items():
        t = prices.get(pid)
        if t and t[2]:
            st = exp_stats.setdefault(exp, {"value": 0.0, "priced": 0})
            st["value"] += t[2]
            st["priced"] += 1
    for p in sorted(sealed, key=lambda x: len(x["name"])):
        t = prices.get(p["id"])
        if not t or not (t[2] or t[0]):
            continue
        key = {"Booster": "booster", "Display": "display", "Elite Trainer Boxes": "etb"}.get(p["cat"])
        if key and not re.search(r"case|half|pok[eé]mon center|sleeved|bundle|\d+x", p["name"], re.I):
            st = exp_stats.setdefault(p["exp"], {"value": 0.0, "priced": 0})
            st.setdefault(key, round(t[2] or t[0], 2))
    for st in exp_stats.values():
        st["value"] = round(st["value"], 2)
    log(f"Cardmarket : {len(prices)} prix, {len(singles)} cartes, {len(sealed)} produits scellés")
    return {"prices": prices, "singles": singles, "sealed": sealed, "exp_names": exp_names,
            "exp_stats": exp_stats, "created": pg.get("createdAt") or datetime.now(timezone.utc).isoformat()}


def tcgplayer(store):
    """Produits scellés par groupe (EN = 3, JP = 85) + prix de toutes les cartes EN."""
    card_prices = {}  # (productId, variante normalisée) -> market
    upcoming = []
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    for cat, lab in (("3", "EN"), ("85", "JP")):
        try:
            groups = jget(f"{TCGCSV}/{cat}/groups")["results"]
        except Exception as e:
            log("TCGCSV groupes", cat, "erreur :", e)
            continue
        store.write(f"tcgp/{cat}/groups.json", groups)
        for gr in groups:
            pub = gr.get("publishedOn") or ""
            d = pub[:10] if pub.endswith("T00:00:00") else ""  # sinon : date inconnue
            if d > today:
                upcoming.append({"name": gr["name"], "date": d, "lang": lab, "group": gr["groupId"], "cat": cat})

        def one(gr):
            gid = gr["groupId"]
            try:
                prods = jget(f"{TCGCSV}/{cat}/{gid}/products")["results"]
                prices = jget(f"{TCGCSV}/{cat}/{gid}/prices")["results"]
            except Exception:
                return gid, None, []
            pm = {}
            for p in prices:
                pm.setdefault(p["productId"], []).append(p)
            out = []
            for p in prods:
                ext = {e["name"]: e["value"] for e in (p.get("extendedData") or [])}
                if "Number" in ext or "Rarity" in ext:
                    continue  # carte à l'unité
                pr = pm.get(p["productId"], [{}])[0]
                out.append({"id": p["productId"], "name": p["name"], "image": p.get("imageUrl"),
                            "url": p.get("url"), "market": pr.get("marketPrice"), "low": pr.get("lowPrice"),
                            "mid": pr.get("midPrice"), "high": pr.get("highPrice")})
            return gid, out, prices

        n_ok = 0
        for gid, sealed, prices in pmap(one, groups, 8):
            if sealed is None:
                old = store.previous(f"tcgp/{cat}/{gid}.json", [])
                store.write(f"tcgp/{cat}/{gid}.json", old)
                continue
            n_ok += 1
            store.write(f"tcgp/{cat}/{gid}.json", sealed)
            if cat == "3":
                for p in prices:
                    if p.get("marketPrice") is not None:
                        card_prices[(p["productId"], norm(p.get("subTypeName")))] = p["marketPrice"]
        log(f"TCGplayer cat {cat} : {n_ok}/{len(groups)} groupes")
    store.write("upcoming.json", sorted(upcoming, key=lambda x: x["date"]))
    return card_prices


def series_all(lang):
    try:
        lst = [s for s in jget(f"{TCGDEX}/{lang}/series") if s["id"] != "tcgp"]  # tcgp = jeu mobile Pocket
    except Exception as e:
        log("séries", lang, "erreur :", e)
        return None

    def one(se):
        try:
            d = jget(f"{TCGDEX}/{lang}/series/{q(se['id'])}")
            return {"id": d["id"], "name": d.get("name"), "logo": d.get("logo"),
                    "releaseDate": d.get("releaseDate"), "sets": d.get("sets") or []}
        except Exception:
            return {"id": se["id"], "name": se.get("name"), "logo": se.get("logo"), "sets": []}
    return pmap(one, lst, 8)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site/data")
    ap.add_argument("--prev", default="", help="URL du dossier data du site en ligne (données de la veille)")
    ap.add_argument("--only", default="", help="test : ne traite que ces extensions (ids séparés par des virgules)")
    ap.add_argument("--max-new", type=int, default=60000, help="nombre max de fiches cartes lues par passage")
    a = ap.parse_args()
    store = Store(a.out, a.prev)
    only = set(filter(None, a.only.split(",")))
    now = datetime.now(timezone.utc)
    t0 = time.time()

    rate = fx()
    CM = cardmarket()
    prices, singles = CM["prices"], CM["singles"]
    tp_prices = tcgplayer(store)

    # ---- extensions de chaque langue
    log("TCGdex : séries et extensions…")
    series = {}
    for lang in LANGS:
        s = series_all(lang)
        if s is None:
            s = store.previous(f"series/{lang}.json", {}).get("series")
        series[lang] = s or []
    set_langs = {}
    for lang in LANGS:
        for se in series[lang]:
            for st in se["sets"]:
                set_langs.setdefault(st["id"], []).append(lang)

    # ---- catalogue : dates de sortie, première apparition
    catalog = store.previous("catalog.json", {})
    today = now.strftime("%Y-%m-%d")
    try:
        gql = json.loads(http(TCGDEX + "/graphql", data=json.dumps({"query": "{ sets { id name releaseDate } }"}).encode(),
                              headers={"Content-Type": "application/json"}).decode())["data"]["sets"]
    except Exception as e:
        log("GraphQL erreur :", e)
        gql = []
    for st in gql:
        e = catalog.setdefault(st["id"], {"firstSeen": today})
        if st.get("releaseDate"):
            e["releaseDate"] = st["releaseDate"]
    new_sets = [sid for sid in set_langs if sid not in catalog]
    for sid in set_langs:
        catalog.setdefault(sid, {"firstSeen": today})
    if new_sets and len(new_sets) < 40:
        log("Nouvelles extensions :", ", ".join(new_sets))

    # ---- photos : index de chaque langue
    log("TCGdex : index des photos…")
    by_lang = {}
    for lang in LANGS:
        try:
            by_lang[lang] = {c["id"]: c["image"] for c in jget(f"{TCGDEX}/{lang}/cards", timeout=180) if c.get("image")}
        except Exception as e:
            log("photos", lang, "erreur :", e)
            by_lang[lang] = {}

    # ---- contenu de chaque extension (dans la langue de référence : anglais si possible)
    todo_sets = [sid for sid in set_langs if not only or sid in only]
    dlang = {sid: ("en" if "en" in set_langs[sid] else set_langs[sid][0]) for sid in todo_sets}

    def get_set(sid):
        for lang in [dlang[sid]] + [l for l in set_langs[sid] if l != dlang[sid]]:
            try:
                return sid, lang, jget(f"{TCGDEX}/{lang}/sets/{q(sid)}")
            except Exception:
                continue
        return sid, None, None
    log(f"TCGdex : contenu de {len(todo_sets)} extensions…")
    set_cards = {}
    for sid, lang, s in pmap(get_set, todo_sets, 12):
        if not s:
            continue
        dlang[sid] = lang
        set_cards[sid] = [c["id"] for c in s.get("cards") or []]
        if s.get("releaseDate") and not catalog[sid].get("releaseDate"):
            catalog[sid]["releaseDate"] = s["releaseDate"]

    # ---- fiche de chaque carte : n° de produit Cardmarket / TCGplayer, rareté (lu une fois, rafraîchi peu à peu)
    cardmap = store.previous("cardmap.json", {})
    now_ts = int(time.time())
    recent_cut = (datetime.fromtimestamp(now_ts - 120 * 86400, timezone.utc)).strftime("%Y-%m-%d")
    need, stale = [], []
    for sid, ids in set_cards.items():
        recent = (catalog[sid].get("releaseDate") or "9999") >= recent_cut
        for cid in ids:
            e = cardmap.get(cid)
            if not e:
                need.append((cid, dlang[sid]))
            elif (recent and now_ts - e["ts"] > 86400) or (not e.get("m") and now_ts - e["ts"] > 3 * 86400) \
                    or now_ts - e["ts"] > 21 * 86400:
                stale.append((e["ts"], cid, dlang[sid]))
    stale.sort()
    fetch = (need + [(c, l) for _, c, l in stale[:3000]])[: a.max_new]

    def get_card(item):
        cid, lang = item
        try:
            c = jget(f"{TCGDEX}/{lang}/cards/{q(cid)}")
        except Exception:
            return cid, None
        pr = c.get("pricing") or {}
        cm = pr.get("cardmarket") or {}
        tp = {k: v for k, v in (pr.get("tcgplayer") or {}).items() if isinstance(v, dict) and v.get("productId")}
        return cid, {"m": cm.get("idProduct"), "t": {k: v["productId"] for k, v in tp.items()},
                     "tm": {k: v.get("marketPrice") for k, v in tp.items() if v.get("marketPrice") is not None},
                     "r": c.get("rarity"), "ts": now_ts}
    log(f"TCGdex : lecture de {len(fetch)} fiches cartes ({len(need)} nouvelles)…")
    done = 0
    for i in range(0, len(fetch), 2000):
        for cid, e in pmap(get_card, fetch[i:i + 2000], 14):
            if e:
                cardmap[cid] = e
                done += 1
        log(f"  … {min(i + 2000, len(fetch))}/{len(fetch)}")
    log(f"TCGdex : {done} fiches lues")
    if not only:
        store.write("cardmap.json", cardmap)

    # ---- raretés traduites (ex. « Special illustration rare » -> « Illustration spéciale rare »)
    log("TCGdex : raretés…")
    rarity = store.previous("rarity.json", {})
    for lang in LANGS:
        try:
            names = jget(f"{TCGDEX}/{lang}/rarities")
        except Exception:
            continue

        def one(nm, lang=lang):
            try:
                return nm, [c["id"] for c in jget(f"{TCGDEX}/{lang}/rarities/{q(nm)}", timeout=120)["cards"]]
            except Exception:
                return nm, []
        votes = {}
        for nm, ids in pmap(one, names, 6):
            for cid in ids:
                r = (cardmap.get(cid) or {}).get("r")
                if r:
                    votes.setdefault(r, Counter())[nm] += 1
        m = {r: c.most_common(1)[0][0] for r, c in votes.items()}
        rarity[lang] = {r: v for r, v in m.items() if r != v}
    store.write("rarity.json", rarity)

    # ---- fichier de chaque extension : prix des cartes, rareté, photo de secours
    def card_entry(cid):
        e = cardmap.get(cid) or {}
        out = {}
        pid = e.get("m")
        if pid:
            out["cmId"] = pid
            t = prices.get(pid)
            if t:
                d = dict(zip(FIELDS, t))
                cm = {k: d[k] for k in CARD_CM if d.get(k) is not None}
                if cm:
                    out["cm"] = cm
        tp = {}
        for var, prod in (e.get("t") or {}).items():
            v = tp_prices.get((prod, norm(var)))
            if v is None:
                v = (e.get("tm") or {}).get(var)
            if v is not None:
                tp[var] = v
        if tp:
            out["tp"] = tp
        if e.get("t"):
            out["tpi"] = next(iter(e["t"].values()))
        if e.get("r"):
            out["r"] = e["r"]
        for lang in LANGS:
            u = by_lang[lang].get(cid)
            if u:
                out["im"] = u
                break
        return out

    for sid, ids in set_cards.items():
        cards = {cid: card_entry(cid) for cid in ids}
        exps = Counter(singles[c["cmId"]][1] for c in cards.values() if c.get("cmId") in singles)
        cm_exp = exps.most_common(1)[0][0] if exps else None
        if cm_exp:
            catalog[sid]["cmExp"] = cm_exp
        store.write(f"sets/{sid}.json", {"id": sid, "cmExp": cm_exp, "cards": cards})
    if not only:
        store.write("catalog.json", catalog)

    # ---- liste des extensions par langue (avec date, valeur du set, prix booster/display)
    def info(sid):
        e = catalog.get(sid) or {}
        out = {"releaseDate": e.get("releaseDate"), "firstSeen": e.get("firstSeen"), "cmExp": e.get("cmExp")}
        st = CM["exp_stats"].get(e.get("cmExp")) if e.get("cmExp") else None
        if st:
            out.update(st)
        return out
    built = now.isoformat(timespec="seconds")
    for lang in LANGS:
        out = []
        for se in series[lang]:
            sets = [{**st, **info(st["id"])} for st in se["sets"]]
            sets.sort(key=lambda x: x.get("releaseDate") or "9999", reverse=True)
            out.append({**se, "sets": sets})
        out.sort(key=lambda se: max([x.get("releaseDate") or "" for x in se["sets"]] + [se.get("releaseDate") or ""]), reverse=True)
        store.write(f"series/{lang}.json", {"series": out, "pending": 0, "lastRefresh": built})

    # ---- produits scellés Cardmarket
    items = []
    for p in CM["sealed"]:
        t = prices.get(p["id"])
        if not t:
            continue
        d = dict(zip(FIELDS, t))
        if d["trend"] is None and d["avg"] is None and d["low"] is None:
            continue
        items.append({**p, "expName": CM["exp_names"].get(p["exp"]),
                      "price": {k: d[k] for k in ("trend", "avg", "low", "avg7", "avg30") if d[k] is not None}})
    store.write("sealed.json", {"items": items, "cats": sorted({p["cat"] for p in CM["sealed"]})})

    # ---- marché : plus fortes hausses / baisses
    for kind in ("single", "sealed"):
        src = singles if kind == "single" else {p["id"]: (p["name"], p["exp"]) for p in CM["sealed"]}
        for window in ("7", "1"):
            base = []
            for pid, (name, exp) in src.items():
                t = prices.get(pid)
                if not t:
                    continue
                pr = dict(zip(FIELDS, t))
                ref, cur, tr = pr["avg30"], pr["avg7"] if window == "7" else pr["avg1"], pr["trend"]
                if not ref or not cur or ref < 1 or cur < 1 or "Code Card" in name:
                    continue
                if tr and (cur - ref) * (tr - ref) < 0:  # pic isolé non confirmé par la tendance
                    continue
                base.append({"id": pid, "name": name, "exp": exp, "expName": CM["exp_names"].get(exp),
                             "cur": cur, "ref": ref, "trend": tr, "chg": round((cur - ref) / ref * 100, 2)})
            for mn in MOVER_MINS:
                rows = sorted((r for r in base if r["ref"] >= mn and r["cur"] >= mn), key=lambda r: r["chg"])
                store.write(f"movers/{kind}_{window}_{mn}.json", {
                    "up": rows[::-1][:60], "down": rows[:60],
                    "top": sorted(rows, key=lambda r: -(r["trend"] or 0))[:60], "count": len(rows)})

    # ---- historique jour par jour (prix actuels + courbe), réparti en petits fichiers
    day = CM["created"][:10]
    names = {**{pid: n for pid, (n, _) in singles.items()}, **{p["id"]: p["name"] for p in CM["sealed"]}}
    status_prev = store.previous("status.json", {})
    days = set(status_prev.get("days") or [])
    if not only:
        log("Historique des prix…")
        shards = pmap(lambda i: store.previous(f"p/{i}.json", {}), range(NSHARD), 16)
        for pid, t in prices.items():
            if pid not in names:
                continue
            sh = shards[pid % NSHARD]
            e = sh.get(str(pid)) or {"h": []}
            e["c"] = list(t)
            e["n"] = names[pid]
            if t[2] is not None or t[6] is not None:
                v = [t[2], t[6]] if t[6] is not None else t[2]
                h = [x for x in e["h"] if x[0] != day]
                h.append([day, v])
                e["h"] = sorted(h)[-HIST_DAYS:]
            sh[str(pid)] = e
        for i, sh in enumerate(shards):
            store.write(f"p/{i}.json", sh)
        days.add(day)

    store.write("status.json", {
        "built": built, "catalog": {"sets": len(catalog), "lastRefresh": built},
        "cardmarket": {"ready": True, "created": CM["created"], "error": None, "snapshots": len(days)},
        "fx": rate, "days": sorted(days)})
    log(f"Terminé en {int(time.time() - t0)} s")


if __name__ == "__main__":
    sys.exit(main())
