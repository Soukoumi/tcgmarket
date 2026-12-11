#!/usr/bin/env python3
"""TCG Market — jeux vidéo et figurines.

Jeux vidéo :
  * CheapShark : prix des boutiques officielles (Steam, Epic Games, GOG, Humble, Fanatical, Green Man Gaming…)
  * Steam      : promotions du moment en euros
  * Epic Games : jeux offerts cette semaine et la suivante
Figurines :
  * TCGCSV (TCGplayer) : catalogue Funko Pop! avec univers et prix quand ils existent

Fichiers écrits : vg/stores.json, vg/deals.json, vg/steam.json, vg/epic.json, fig/index.json
"""
import datetime
import argparse
import html
import json
import os
import re
import sys
import time
import urllib.request
import urllib.parse
from collections import Counter

from build import Store, jget, log

CS = "https://www.cheapshark.com/api/1.0/"
CS_UA = {"User-Agent": "Collectiverse-site/1.0 (price comparison hobby site)"}
TCGCSV = "https://tcgcsv.com/tcgplayer"


def cs(path):
    time.sleep(1.2)  # CheapShark demande de rester raisonnable
    return jget(CS + path, headers=CS_UA, tries=3)


STEAM_ADULT = re.compile(r"hentai|nsfw|\bsex|sexy|lewd|ecchi|waifu|nude|naked|porn|erotic|18\+|r-?18|uncensored", re.I)


FR_MOIS = {"janv": 1, "févr": 2, "fevr": 2, "mars": 3, "avr": 4, "mai": 5, "juin": 6, "juil": 7, "août": 8, "aout": 8, "sept": 9, "oct": 10, "nov": 11, "déc": 12, "dec": 12}


def steam_date(t):
    """« 4 nov. 2026 » -> « 2026-11-04 » (None si la date n'est pas précise)."""
    m = re.match(r"\s*(\d{1,2})\s+([a-zéû]+)\.?\s+(\d{4})", (t or "").lower())
    if not m or m.group(2)[:4].rstrip(".") not in FR_MOIS and m.group(2) not in FR_MOIS:
        return None
    mo = FR_MOIS.get(m.group(2)) or FR_MOIS.get(m.group(2)[:4].rstrip("."))
    try:
        return datetime.date(int(m.group(3)), mo, int(m.group(1))).isoformat()
    except (ValueError, TypeError):
        return None


def video_games(store):
    try:
        stores = [{"id": s["storeID"], "name": s["storeName"], "icon": "https://www.cheapshark.com" + s["images"]["icon"]}
                  for s in cs("stores") if s.get("isActive")]
        store.write("vg/stores.json", stores)
    except Exception as e:
        log("CheapShark boutiques erreur :", e)

    lists = {
        "best": ("deals?sortBy=Deal%20Rating&pageSize=60&pageNumber={p}", 4),
        "aaa": ("deals?AAA=1&sortBy=Deal%20Rating&pageSize=60&pageNumber={p}", 2),
        "top": ("deals?metacritic=80&sortBy=Metacritic&pageSize=60&pageNumber={p}", 2),
        "cheap": ("deals?upperPrice=5&steamRating=80&sortBy=Deal%20Rating&pageSize=60&pageNumber={p}", 2),
        "free": ("deals?upperPrice=0&sortBy=Recent&pageSize=60&pageNumber={p}", 1),
        "recent": ("deals?sortBy=Recent&pageSize=60&pageNumber={p}", 2),
    }
    keep = ("title", "dealID", "storeID", "gameID", "salePrice", "normalPrice", "savings", "metacriticScore",
            "steamRatingText", "steamRatingPercent", "steamAppID", "releaseDate", "thumb", "dealRating")
    out = {}
    for k, (path, pages) in lists.items():
        rows = []
        for p in range(pages):
            try:
                rows += [{f: d.get(f) for f in keep} for d in cs(path.format(p=p))]
            except Exception as e:
                log("CheapShark", k, "erreur :", e)
                break
        out[k] = rows
    if any(out.values()):
        store.write("vg/deals.json", {"lists": out, "built": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
        log("Jeux vidéo : " + ", ".join(f"{k} {len(v)}" for k, v in out.items()))

    try:
        d = jget("https://store.steampowered.com/api/featuredcategories?cc=fr&l=french")
        items = []
        for cat in ("specials", "top_sellers", "new_releases"):
            for it in (d.get(cat) or {}).get("items") or []:
                items.append({"list": cat, "id": it.get("id"), "name": it.get("name"), "img": it.get("header_image"),
                              "final": (it.get("final_price") or 0) / 100, "orig": (it.get("original_price") or 0) / 100,
                              "disc": it.get("discount_percent") or 0, "until": it.get("discount_expiration")})
        store.write("vg/steam.json", items)
        log(f"Steam : {len(items)} jeux")
    except Exception as e:
        log("Steam erreur :", e)

    # listes Steam en euros (comme l'onglet Nintendo) : promos, meilleures ventes, nouveautés, prochaines sorties, gratuits
    lists = {}
    STEAM_LISTS = (("promos", "specials=1&category1=998", 2), ("populaires", "filter=topsellers&category1=998&hidef2p=1", 2), ("nouveautes", "filter=popularnew&category1=998", 3),
                   ("avenir", "filter=popularwishlist&category1=998", 2), ("gratuits", "maxprice=free&filter=topsellers&category1=998", 1))
    for key, filt, pages in STEAM_LISTS:
        try:
            html_all = ""
            for pg in range(pages):
                d = jget(f"https://store.steampowered.com/search/results/?query&start={pg * 100}&count=100&cc=fr&l=french&infinite=1&{filt}")
                html_all += d.get("results_html") or ""
                time.sleep(1)
            rows, seen = [], set()
            for r in html_all.split('<a href="https://store.steampowered.com/app/')[1:]:
                aid = re.match(r"(\d+)", r)
                t = re.search(r'<span class="title">([^<]*)', r)
                if not (aid and t):
                    continue
                name = html.unescape(t.group(1)).strip()
                if STEAM_ADULT.search(name):
                    continue
                rel = re.search(r'search_released[^>]*>\s*([^<]*)', r)
                im = re.search(r'<img src="([^"]+)"', r)
                pf = re.search(r'data-price-final="(\d+)"', r)
                op = re.search(r'discount_original_price">([^<]*)', r)
                final = int(pf.group(1)) / 100 if pf else None
                if not final and not re.search(r'discount_final_price[^>]*>\s*(Gratuit|Free|Jouer gratuitement)', r, re.I):
                    final = None  # pas encore de prix (jeu à venir)
                orig = float(op.group(1).replace("€", "").replace(" ", "").replace(",", ".").replace("--", "00")) if op else final
                if int(aid.group(1)) in seen:
                    continue
                # contenu adulte : avertissements Steam 3 (sexuel adulte) et 4 (nudité fréquente), tags Hentai et NSFW
                tg = re.search(r'data-ds-tagids="\[([^\]]*)', r)
                ds = re.search(r'data-ds-descids="\[([^\]]*)', r)
                if (set(ds.group(1).split(",")) if ds else set()) & {"3", "4"} or (set(tg.group(1).split(",")) if tg else set()) & {"9130", "24904"}:
                    continue
                seen.add(int(aid.group(1)))
                img = im.group(1).replace("capsule_sm_120", "capsule_231x87") if im else ""
                if re.search(r"/apps/\d+/capsule_231x87", img):  # ancienne adresse : la grande image existe
                    img = re.sub(r"capsule_231x87\.jpg", "header.jpg", img)
                rows.append({"id": int(aid.group(1)), "name": name, "img": img, "date": rel.group(1).strip() if rel else "", "iso": steam_date(rel.group(1) if rel else ""), "final": final, "orig": orig,
                             "disc": round(100 - final * 100 / orig) if final is not None and orig else 0, "free": final == 0})
            if key == "nouveautes":  # seulement les jeux sortis ces 4 derniers mois
                lim = (datetime.date.today() - datetime.timedelta(days=120)).isoformat()
                rows = [x for x in rows if x.get("iso") and lim <= x["iso"] <= datetime.date.today().isoformat()]
            lists[key] = rows
        except Exception as e:
            log("Steam liste", key, "erreur :", e)
    if lists:
        prev = store.previous("vg/steam_lists.json", None) or {}
        for k, _, _ in STEAM_LISTS:
            if not lists.get(k) and prev.get(k):
                lists[k] = prev[k]
        store.write("vg/steam_lists.json", lists)
        log("Steam listes : " + ", ".join(f"{k} {len(v)}" for k, v in lists.items()))

    try:
        d = jget("https://store-site-backend-static-ipv4.ak.epicgames.com/freeGamesPromotions?locale=fr&country=FR&allowCountries=FR")
        games = []
        for el in d["data"]["Catalog"]["searchStore"]["elements"]:
            promo = el.get("promotions") or {}
            for kind, key in (("now", "promotionalOffers"), ("next", "upcomingPromotionalOffers")):
                for grp in promo.get(key) or []:
                    for off in grp.get("promotionalOffers") or []:
                        if (off.get("discountSetting") or {}).get("discountPercentage") != 0:
                            continue  # pas gratuit
                        slug = el.get("productSlug") or next((m.get("pageSlug") for m in (el.get("catalogNs") or {}).get("mappings") or []), None) \
                            or next((m.get("pageSlug") for m in el.get("offerMappings") or []), None)
                        img = next((i["url"] for i in el.get("keyImages") or [] if i.get("type") in ("OfferImageWide", "DieselStoreFrontWide")), None) \
                            or next((i["url"] for i in el.get("keyImages") or []), None)
                        games.append({"when": kind, "title": el.get("title"), "img": img, "start": off.get("startDate"),
                                      "end": off.get("endDate"), "url": f"https://store.epicgames.com/fr/p/{slug}" if slug else "https://store.epicgames.com/fr/free-games",
                                      "price": ((el.get("price") or {}).get("totalPrice") or {}).get("fmtPrice", {}).get("originalPrice")})
        store.write("vg/epic.json", games)
        log(f"Epic : {len(games)} jeux gratuits")
    except Exception as e:
        log("Epic erreur :", e)


def figurines(store):
    try:
        groups = jget(f"{TCGCSV}/29/groups")["results"]
    except Exception as e:
        log("Funko erreur :", e)
        return
    items = []
    for gr in groups:
        gid = gr["groupId"]
        try:
            prods = jget(f"{TCGCSV}/29/{gid}/products")["results"]
            prices = jget(f"{TCGCSV}/29/{gid}/prices")["results"]
        except Exception as e:
            log("Funko groupe", gid, "erreur :", e)
            continue
        pm = {}
        for p in prices:
            v = p.get("marketPrice") or p.get("midPrice") or p.get("lowPrice")
            if v is not None:
                pm[p["productId"]] = max(v, pm.get(p["productId"], 0))
        upcoming = "upcoming" in gr["name"].lower()
        for p in prods:
            ext = {e["name"]: e["value"] for e in p.get("extendedData") or []}
            name = p["name"]
            series = (ext.get("Series") or "").strip() or (name.split(":")[0].strip() if ":" in name else "")
            items.append([p["productId"], name, series, ext.get("Genre") or "", ext.get("Number") or "",
                          ext.get("Printing") or ("Exclusive" if ext.get("Rarity") == "Exclusive" else ""),
                          pm.get(p["productId"]), gid, 1 if upcoming else 0])
    if not items:
        return
    uni = Counter(i[2] for i in items if i[2])
    genres = Counter(i[3] for i in items if i[3])
    store.write("fig/index.json", {"items": items, "universes": uni.most_common(80), "genres": genres.most_common(20)})
    log(f"Figurines : {len(items)} Funko Pop!, {sum(1 for i in items if i[6])} avec prix")


# gammes et licences : lues dans site/config/figurines.json (même fichier que la page Figurines)
FIG_CONFIG = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "site", "config", "figurines.json"), encoding="utf-8"))
FIG_LINES = [x["cle"] for x in FIG_CONFIG["styles"]]
FIG_UNIV = [x["cle"] for x in FIG_CONFIG["licences"]]
UNIV_Q = {x["cle"]: x["recherche"] for x in FIG_CONFIG["licences"] if x.get("recherche") and x["recherche"] != x["cle"]}
LINE_Q = {x["cle"]: x.get("recherche") or x["cle"] for x in FIG_CONFIG["styles"]}
COMBO_LINES = [x["cle"] for x in FIG_CONFIG["styles"] if x.get("combinaisons")]
COMBO_UNIV = [x["cle"] for x in FIG_CONFIG["licences"] if x.get("combinaisons")]
FIG_EXCLUDE = re.compile(FIG_CONFIG.get("securite", {}).get("exclure") or r"(?!)", re.I)


GOODIES = {"keychain": "keychain", "mousepad": "mousepad", "playmat": "playmat", "mug": "mug", "plush": "plush",
           "tapestry": "tapestry", "acrylic": "acrylic stand", "tshirt": "t-shirt", "bag": "bag", "cushion": "cushion", "binder": "card binder"}
GOODIES_UNIV = FIG_UNIV[:17] + ["Star Wars", "Marvel", "Harry Potter", "Zelda", "Final Fantasy",
                                "Sanrio", "Chiikawa", "Sumikko Gurashi", "Rilakkuma", "Kirby", "Ghibli", "Mofusand",
                                "Animal Crossing", "Super Mario", "Sonic", "Disney"]
GOODIES_CFG = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "site", "config", "goodies.json"), encoding="utf-8"))
GOODIES_UNIV += [u for u in GOODIES_CFG.get("univers_en_plus", []) if u not in GOODIES_UNIV]
UNIV_Q.update({"Super Mario": "Mario", "Ghibli": "Ghibli"})
# pages de résultats (24 produits par page) lues en plus des 10 premiers résultats, par catégorie
GOOD_PAGES = {"plush": 3, "keychain": 2, "acrylic": 2, "tapestry": 1, "mousepad": 1, "mug": 1, "cushion": 1}
GOOD_EXTRA = {"plush|Pokémon": [("Pokemon plush", 15), ("Pokemon fit plush", 4), ("Pokemon mocchi mocchi plush", 2), ("Pokemon center plush", 4)],
              "plush|Sanrio": [("Sanrio plush", 6)], "plush|Chiikawa": [("Chiikawa plush", 5)], "plush|Kirby": [("Kirby plush", 4)],
              "plush|Sumikko Gurashi": [("Sumikko Gurashi plush", 4)], "plush|Ghibli": [("Ghibli plush", 4)], "plush": [("plush", 6)],
              "keychain|Pokémon": [("Pokemon keychain", 5), ("Pokemon rubber strap", 3), ("Pokemon acrylic keychain", 3)],
              "acrylic|Pokémon": [("Pokemon acrylic stand", 4)], "mug|Pokémon": [("Pokemon mug", 2)], "tapestry|Pokémon": [("Pokemon poster", 2)]}


def solaris(queries, want_type):
    """Recherche publique de la boutique Solaris Japan : photo, prix, lien. Une requête à la fois, pour rester poli."""
    prods, res = {}, {}
    for key, q in queries.items():
        rows = None
        for attempt in range(3):
            try:
                d = jget("https://solarisjapan.com/search/suggest.json?q=" + urllib.parse.quote(q)
                         + "&resources%5Btype%5D=product&resources%5Blimit%5D=10", tries=1)
                rows = d["resources"]["results"]["products"]
                break
            except Exception:
                time.sleep(3 * (attempt + 1))
        time.sleep(0.4)
        if rows is None:
            continue
        hs = []
        for p in rows:
            h, img = p.get("handle"), p.get("image")
            if not h or not img or not (want_type(p, key) if callable(want_type) else p.get("type") == want_type):
                continue
            if "cdn.shopify.com" in img:
                img = re.sub(r"(\.(jpe?g|png|webp))(\?|$)", r"_400x\1\3", img, count=1)
            prods[h] = [p.get("title", ""), float(p.get("price") or 0) or None, img,
                        "https://solarisjapan.com/products/" + h, 1 if p.get("available") else 0]
            hs.append(h)
        res[key] = hs
    return prods, res


def solaris_pages(q, pages):
    """Pages de résultats de recherche Solaris Japan (24 produits par page) : nom, prix, photo, lien."""
    out = []
    for pg in range(1, pages + 1):
        h = None
        for attempt in range(3):
            try:
                h = urllib.request.urlopen(urllib.request.Request("https://solarisjapan.com/search?type=product&q=" + urllib.parse.quote(q) + f"&page={pg}",
                                                                  headers={"User-Agent": CS_UA["User-Agent"]}), timeout=40).read().decode("utf-8", "replace")
                break
            except Exception:
                time.sleep(4 * (attempt + 1))
        time.sleep(0.6)
        if not h:
            break
        n = 0
        for b in h.split('class="product__item')[1:]:
            m = re.search(r'href="/products/([^"?]+)', b)
            t = re.search(r'<h3 class="title">([^<]+)</h3>', b)
            im = re.search(r'<img[^>]+src="([^"]+)"', b)
            if not (m and t and im):
                continue
            new = used = None
            for lab in b.split('class="product-label product-label--')[1:]:
                pr = re.search(r'class="money">\$?([\d,.]+)', lab)
                if not pr:
                    continue
                v = float(pr.group(1).replace(",", ""))
                if "Pre owned" in lab[:300]:
                    used = v
                else:
                    new = v
            img = im.group(1)
            img = ("https:" + img) if img.startswith("//") else img
            title = html.unescape(t.group(1)).strip()
            if new is None and used is not None:
                title += " (occasion)"
            price = new if new is not None else used
            out.append((m.group(1), [title, price, img, "https://solarisjapan.com/products/" + m.group(1), 1 if price is not None else 0]))
            n += 1
        if n < 20:
            break
    return out


def keep_previous(store, name, prods, res):
    """Une recherche qui échoue garde ses résultats de la fois précédente."""
    prev = store.previous(name, None) or {}
    for k, hs in (prev.get("q") or {}).items():
        if not res.get(k) and hs:
            res[k] = hs
            for h in hs:
                if h in (prev.get("products") or {}):
                    prods.setdefault(h, prev["products"][h])


# un produit des pages de résultats est une figurine si son nom le dit, et pas un goodie
FIG_WORD = re.compile(r"figur|statue|moncolle|scale world|shokugan|nendoroid|figma|g\.e\.m|artfx|figuarts|pop up parade|diorama|model kit|plamo|trading figure|re-?ment|candy toy|putitto|ippai collection|kitan club|terrarium|plastic model|nosechara|eraser|takara tomy a\.?r\.?t\.?s", re.I)
FIG_GOODS = re.compile(r"plush|mascot|key ?(chain|holder|ring)|strap|\bmug|tapestry|towel|\bcards?\b|sleeve|\bbag\b|pouch|sticker|badge|t-?shirt|cushion|nuigurumi|munyumaru|mochi|trading card|booster (box|pack)|complete box|\bdeck\b|\bsong|\bcd\b", re.I)


NIN = "https://searching.nintendo-europe.com/fr/select?wt=json&q=*&fq=type:GAME&"
PRIX = "price_regular_f:[0.01 TO *]"


def nintendo(store):
    """Jeux Nintendo (eShop France, prix en euros) : promos, les plus populaires, sorties à venir."""
    def q(fqs, rows, sort):
        d = jget(NIN + urllib.parse.urlencode([("fq", f) for f in fqs] + [("rows", rows), ("sort", sort)]))
        out = []
        for x in d["response"]["docs"]:
            img = x.get("image_url_sq_s") or ""
            out.append({"t": x.get("title", ""), "p": x.get("price_regular_f"), "s": x.get("price_discounted_f") if x.get("price_has_discount_b") else None,
                        "pc": int(x.get("price_discount_percentage_f") or 0), "lo": x.get("price_lowest_f"), "sys": ", ".join(x.get("system_names_txt") or []),
                        "img": ("https:" + img) if img.startswith("//") else img, "u": "https://www.nintendo.com" + x["url"] if x.get("url") else "",
                        "d": max(x.get("dates_released_dts") or [""])[:10], "age": x.get("age_rating_value") or ""})
        return out
    try:
        res = {"promos": q(["price_has_discount_b:true", PRIX], 400, "popularity asc"),
               "populaires": q([PRIX], 400, "popularity asc"),
               "nouveautes": q(["dates_released_dts:[NOW-60DAYS TO NOW]", PRIX], 200, "dates_released_dts desc"),
               "avenir": q(["dates_released_dts:[NOW TO *]"], 200, "dates_released_dts asc")}
        store.write("vg/nintendo.json", res)
        log(f"Nintendo eShop : {sum(len(v) for v in res.values())} jeux")
    except Exception as e:
        log(f"Nintendo eShop indisponible ({e}), données précédentes gardées")
        prev = store.previous("vg/nintendo.json", None)
        if prev:
            store.write("vg/nintendo.json", prev)


def _artoyz_get(url):
    for attempt in range(4):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": CS_UA["User-Agent"]}), timeout=40).read().decode("utf-8", "replace")
        except Exception:
            time.sleep(15 * (attempt + 1))
    return None


def _artoyz_cards(h):
    """Fiches produits d'une page Artoyz : [nom, prix €, photo, lien, dispo, ancien prix, devise, boutique]."""
    out = []
    def num(m):
        if not m:
            return None
        v = re.sub(r"[^\d,.]", "", m.group(1))
        return float(v.replace(".", "").replace(",", ".") if "," in v else v)
    for c in h.split('<product-card class="product-card"')[1:]:
        hd = re.search(r'handle="([^"]+)"', c)
        t = re.search(r'class="product-title[^"]*"[^>]*>([^<]+)</a>', c)
        if not (hd and t):
            continue
        im = re.search(r'<img src="([^"]+)"', c)
        img = html.unescape(im.group(1)) if im else ""
        img = re.sub(r"width=\d+", "width=500", ("https:" + img) if img.startswith("//") else img)
        out.append([html.unescape(t.group(1)).strip(), num(re.search(r'<sale-price[^>]*>.*?</span>\s*([\d\s.,]+)\s*€', c, re.S)), img,
                    "https://artoyz.com/products/" + hd.group(1), 0 if re.search(r"[ée]puis[ée]|sold.?out|rupture", c, re.I) else 1,
                    num(re.search(r'<compare-at-price[^>]*>.*?</span>\s*([\d\s.,]+)\s*€', c, re.S)), "EUR", "Artoyz (Paris)"])
    return out


def artoyz_pages(q, pages=2):
    """Recherche sur Artoyz (boutique d'art toys à Paris, prix en euros)."""
    out = []
    for pg in range(1, pages + 1):
        h = _artoyz_get("https://artoyz.com/search?type=product&q=" + urllib.parse.quote(q) + f"&page={pg}")
        time.sleep(2)
        if not h:
            break
        rows = _artoyz_cards(h)
        out += rows
        if len(rows) < 40:
            break
    return out


def artoyz_collection(col):
    """Toutes les pages d'une collection Artoyz."""
    out = []
    for pg in range(1, 40):
        h = _artoyz_get(f"https://artoyz.com/collections/{col}?page={pg}")
        time.sleep(2)
        if not h:
            break
        rows = _artoyz_cards(h)
        out += rows
        if len(rows) < 20:
            break
    return out


def shopify_suggest(domain, shop, cur, q):
    """Recherche rapide d'une boutique Shopify (10 produits max) : nom, prix, photo, lien, dispo."""
    u = f"https://{domain}/search/suggest.json?q=" + urllib.parse.quote(q) + "&resources%5Btype%5D=product&resources%5Blimit%5D=10"
    for attempt in range(3):
        try:
            j = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": CS_UA["User-Agent"]}), timeout=30).read())
            break
        except Exception:
            time.sleep(10 * (attempt + 1))
    else:
        return []
    out = []
    for p in j.get("resources", {}).get("results", {}).get("products", []):
        try:
            price = float(p.get("price") or 0) or None
            old = float(p.get("compare_at_price_max") or 0) or None
        except ValueError:
            price = old = None
        img = p.get("image") or (p.get("featured_image") or {}).get("url") or ""
        if img and "cdn.shopify.com" in img:
            img += ("&" if "?" in img else "?") + "width=500"
        out.append([p.get("title", "").strip(), price, img, f"https://{domain}/products/" + p.get("handle", ""), 1 if p.get("available") else 0,
                    old if old and price and old > price else None, cur, shop, p.get("vendor") or ""])
    return out


def blindbox(store):
    """Séries de blind box (Pop Mart, Sonny Angel, Smiski…) avec photos et prix : Artoyz (Paris, €) + boutiques Shopify (USD)."""
    cfg = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "site", "config", "blindbox.json"), encoding="utf-8"))
    prev = store.previous("fig/blindbox.json", None) or {}
    bad = lambda r: FIG_EXCLUDE.search(r[0]) or re.search(r"carte cadeau|gift card|mystery bundle|shipping", r[0], re.I)
    # tout le catalogue blind box d'Artoyz, rangé ensuite par série
    catalogue = []
    for col in cfg.get("collections_artoyz", []):
        rows = artoyz_collection(col)
        log("Blind box Artoyz", col, len(rows))
        catalogue += rows
    out, used = {}, set()
    for s in cfg["series"]:
        rx = re.compile(s.get("motif") or re.escape(s["nom"]), re.I)
        rows = []
        try:
            rows += [r for r in artoyz_pages(s["recherche"], 1) if rx.search(r[0])]
            rows += [r for r in catalogue if rx.search(r[0])]
            for dom, shop, cur in cfg.get("boutiques", []):
                rows += [r[:8] for r in shopify_suggest(dom, shop, cur, s["recherche"]) if rx.search(r[0] + " " + r[8])]
                time.sleep(1)
        except Exception as e:
            log("Blind box", s["nom"], "erreur :", e)
        seen = set()
        rows = [r for r in rows if not bad(r) and not (r[3] in seen or seen.add(r[3]))]
        used |= seen
        out[s["nom"]] = rows or (prev.get(s["nom"]) or [])
    autres = [r for r in catalogue if r[3] not in used and not bad(r)]
    seen = set()
    out["Autres blind box"] = [r for r in autres if not (r[3] in seen or seen.add(r[3]))] or prev.get("Autres blind box") or []
    store.write("fig/blindbox.json", out)
    log("Blind box : " + ", ".join(f"{k} {len(v)}" for k, v in out.items()) + f" — total {sum(len(v) for v in out.values())}")


def figurines_premium(store):
    queries = {l: LINE_Q[l] for l in FIG_LINES}
    queries.update({u: UNIV_Q.get(u, u) + " figure" for u in FIG_UNIV})
    queries.update({f"{l}|{u}": f"{LINE_Q[l]} {UNIV_Q.get(u, u)}" for l in COMBO_LINES for u in COMBO_UNIV})
    prods, res = solaris(queries, lambda p, k: p.get("type") == "Figure" and not FIG_EXCLUDE.search(p.get("title", "")))
    # au-delà des 10 premiers résultats : pages de résultats complètes (champ « pages » de la config)
    for x in FIG_CONFIG.get("styles", []) + FIG_CONFIG.get("licences", []):
        rx = re.compile(x.get("motif") or re.escape(x["cle"]), re.I)
        for q, n in x.get("pages") or []:
            for h, row in solaris_pages(q, n):
                t = row[0]
                if not (rx.search(t) and FIG_WORD.search(t)) or FIG_GOODS.search(t) or FIG_EXCLUDE.search(t):
                    continue
                prods.setdefault(h, row)
                if h not in res.setdefault(x["cle"], []):
                    res[x["cle"]].append(h)
    # autres boutiques (Manga Shop, Good Smile, Iron Studios…) : même recherche par style et par licence
    more = 0
    not_fig = re.compile(r"acrylic|standee|apparel|hoodie|poster|wall scroll|\bpin\b|coaster|gift card|sweater|jacket", re.I)
    fig_word2 = re.compile(r"funko|vinyl|\bbust|buste|action figure|minifig|\bpop!|sofvi|grandista|ichibansho|masterlise|glitter ?& ?glamours|qposket|q posket", re.I)
    for b in (FIG_CONFIG.get("boutiques") or {}).get("liste", []):
        n0 = more
        for x in FIG_CONFIG.get("styles", []) + FIG_CONFIG.get("licences", []):
            if x.get("images") is False:
                continue
            rx = re.compile(x.get("motif") or re.escape(x["cle"]), re.I)
            q = x.get("recherche") or x["cle"]
            for r in shopify_suggest(b["domaine"], b["nom"], b["devise"], q):
                t = r[0]
                if not r[2] or not rx.search(t) or FIG_GOODS.search(t) or FIG_EXCLUDE.search(t) or not_fig.search(t):
                    continue
                if not b.get("toutes_figurines") and not (FIG_WORD.search(t) or fig_word2.search(t)):
                    continue
                h = b["domaine"].replace("www.", "") + ":" + r[3].rsplit("/", 1)[-1]
                if h not in prods:
                    prods[h] = [t, r[1], r[2], r[3], r[4], r[6], r[7]]
                    more += 1
                if h not in res.setdefault(x["cle"], []):
                    res[x["cle"]].append(h)
            time.sleep(0.3)
        log(f"Figurines {b['nom']} : {more - n0} produits")
    keep_previous(store, "fig/hi.json", prods, res)
    if res:
        store.write("fig/hi.json", {"products": prods, "q": res})
        log(f"Figurines haut de gamme : {len(prods)} produits avec photo ({len(res)}/{len(queries)} recherches)")


def goodies(store):
    queries = {k: q for k, q in GOODIES.items()}
    queries.update({f"{k}|{u}": f"{UNIV_Q.get(u, u)} {q}" for k, q in GOODIES.items() for u in GOODIES_UNIV})
    words = {"keychain": r"key ?(chain|holder|ring)|strap", "mousepad": r"mouse ?pad", "playmat": r"play ?mat|rubber mat", "mug": r"\bmug|cup\b",
             "plush": r"plush|nuigurumi|mascot|stuffed", "tapestry": r"tapestry|poster", "acrylic": r"acrylic", "tshirt": r"t-?shirt|tee\b",
             "bag": r"\bbag|tote|pouch|backpack", "cushion": r"cushion|pillow", "binder": r"binder|card file|album"}
    def ok(p, key):
        rx = words.get(key.split("|")[0])
        return bool(rx and re.search(rx, p.get("title", ""), re.I)) or (p.get("type") == "Merchandise" and not rx)
    prods, res = solaris(queries, ok)
    # au-delà des 10 premiers résultats : pages de résultats complètes
    extra = {}
    for k in queries:
        cat = k.split("|")[0]
        if k in GOOD_EXTRA:
            extra[k] = GOOD_EXTRA[k]
        elif GOOD_PAGES.get(cat):
            extra[k] = [(queries[k], GOOD_PAGES[cat])]
    for k, lst in extra.items():
        for q, n in lst:
            for h, row in solaris_pages(q, n):
                if not ok({"title": row[0]}, k):
                    continue
                prods.setdefault(h, row)
                if h not in res.setdefault(k, []):
                    res[k].append(h)
    # boutiques officielles et spécialisées (Sanrio, Pusheen, JapanLA, Kawaiies, Kidrobot…) : 10 produits par recherche
    try:
        gbp = jget("https://api.frankfurter.app/latest?from=GBP&to=EUR")["rates"]["EUR"]
    except Exception:
        gbp = 1.17
    nshop = 0
    for k, q in queries.items():
        cat, _, univ = k.partition("|")
        if cat not in GOODIES_CFG.get("categories_cherchees", []):
            continue
        for b in GOODIES_CFG.get("boutiques", []):
            lic = b.get("licences") or ["*"]
            if "*" not in lic and univ not in lic:
                continue
            if b.get("categories") and cat not in b["categories"]:
                continue
            for r in shopify_suggest(b["domaine"], b["nom"], b["devise"], q):
                if not r[2] or not ok({"title": r[0]}, k):
                    continue
                if r[6] == "GBP":
                    r[1] = round(r[1] * gbp, 2) if r[1] else None
                    r[6] = "EUR"
                h = b["domaine"].replace("www.", "") + ":" + r[3].rsplit("/", 1)[-1]
                prods.setdefault(h, [r[0], r[1], r[2], r[3], r[4], r[6], r[7]])
                if h not in res.setdefault(k, []):
                    res[k].append(h)
                    nshop += 1
            time.sleep(0.3)
    log(f"Goodies boutiques : {nshop} produits")
    keep_previous(store, "goodies/index.json", prods, res)
    # accessoires de jeux de cartes (TCGplayer) : tapis, protège-cartes, boîtes, classeurs
    tcg = {}
    for key, cat in (("playmat", 35), ("sleeves", 31), ("deckbox", 32), ("binder", 50)):
        rows = []
        try:
            for gr in jget(f"{TCGCSV}/{cat}/groups")["results"]:
                try:
                    pr = {p["productId"]: p.get("marketPrice") or p.get("midPrice") or p.get("lowPrice")
                          for p in jget(f"{TCGCSV}/{cat}/{gr['groupId']}/prices")["results"]}
                    for p in jget(f"{TCGCSV}/{cat}/{gr['groupId']}/products")["results"]:
                        if pr.get(p["productId"]):
                            rows.append([p["productId"], p["name"], pr[p["productId"]], gr["name"]])
                except Exception:
                    continue
        except Exception as e:
            log("TCGplayer accessoires", cat, "erreur :", e)
        rows.sort(key=lambda r: -r[2])
        tcg[key] = rows[:1500]
    store.write("goodies/index.json", {"products": prods, "q": res, "tcg": tcg})
    log(f"Goodies : {len(prods)} produits Solaris, " + ", ".join(f"{k} {len(v)}" for k, v in tcg.items()))


# petits créateurs : boutiques Shopify indépendantes (liste choisie à la main, contenu vérifié)
CREATORS = [
    {"id": "safir", "name": "Safir", "url": "https://safircards.com", "kind": "Jeu de cartes indépendant",
     "desc": "Un jeu de cartes fantasy original : trois royaumes, dragons et héros inspirés des mythologies, illustrés par des artistes du monde entier. Parties de moins de 30 minutes.",
     "logo": "https://safircards.com/cdn/shop/files/logo_v2_bleu.png", "cards_page": "/pages/les-cartes"},
    {"id": "alphaclash", "name": "Alpha Clash", "url": "https://www.alphaclashtcg.com", "kind": "Jeu de cartes indépendant", "game": "alpha-clash", "shop": False,
     "desc": "Jeu de cartes de Rising Empire Studios, qui vend désormais ses extensions directement aux joueurs, sans distributeur.",
     "logo": "https://static1.squarespace.com/static/6accc68ed0b9ed073ca2f38e/t/6accc74ad0b9ed073ca33a11/1677512730939/Alpha+Clash+Logo.png?format=500w"},
    {"id": "elestrals", "name": "Elestrals", "url": "https://www.elestrals.com", "kind": "Jeu de cartes indépendant", "game": "elestrals", "shop": False,
     "desc": "Un monde de créatures mythiques à collectionner, né d’un projet participatif.", "banner": "https://media.elestrals.com/media/hero-bg-1.png"},
    {"id": "grandarchive", "name": "Grand Archive", "url": "https://www.gatcg.com", "kind": "Jeu de cartes indépendant", "game": "grandarchive", "shop": False,
     "desc": "Jeu de cartes au style animé, créé par une petite équipe de joueurs passionnés.", "banner": "http://www.gatcg.com/_nuxt/img/facebook-og.391428e.jpg"},
    {"id": "cyberpunk", "name": "Cyberpunk TCG", "url": "https://cyberpunktcg.com", "kind": "Jeu de cartes", "game": "cyberpunk", "shop": False,
     "desc": "Le jeu de cartes officiel de l’univers Cyberpunk, dans les rues de Night City.", "banner": "https://cyberpunktcg.com/images/night-city-banner.jpeg"},
    {"id": "sorcery", "name": "Sorcery: Contested Realm", "url": "https://sorcerytcg.com", "kind": "Jeu de cartes indépendant", "game": "sorcery", "shop": False,
     "desc": "Jeu de cartes de fantasy aux illustrations peintes à la main, façon années 90."},
]
# illustrations écartées après vérification (trop suggestives pour le site)
SKIP_CARD_IMG = {"adinas_bis.webp", "44_-_danseuse_de_kin.webp", "122_-_suika.webp"}
SKIP_HANDLE = re.compile(r"offert|points|cadeau|copie", re.I)


def creators(store):
    out = []
    for c in CREATORS:
        items = []
        if c.get("shop") is False:
            out.append({**c, "currency": "EUR", "items": []})
            continue
        try:
            sm = urllib.request.urlopen(urllib.request.Request(c["url"] + "/sitemap.xml", headers={"User-Agent": CS_UA["User-Agent"]}), timeout=30).read().decode()
            sub = re.findall(r"<loc>([^<]*sitemap_products[^<]*)</loc>", sm)
            sub = [u.replace("&amp;", "&") for u in sub if "/en/" not in u][:1]
            handles = []
            for u in sub:
                x = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": CS_UA["User-Agent"]}), timeout=30).read().decode()
                handles += re.findall(r"<loc>" + re.escape(c["url"]) + r"/products/([^<]+)</loc>", x)
            for h in handles:
                if SKIP_HANDLE.search(h):
                    continue
                try:
                    pj = jget(f"{c['url']}/products/{h}.js", headers=CS_UA, tries=2)
                except Exception:
                    continue
                img = pj.get("featured_image") or ""
                if img.startswith("//"):
                    img = "https:" + img
                if not img or not pj.get("price"):
                    continue
                items.append([pj["title"], pj["price"] / 100, img + ("&" if "?" in img else "?") + "width=500", f"{c['url']}/products/{h}", 1 if pj.get("available") else 0])
                time.sleep(0.3)
        except Exception as e:
            log("Créateur", c["name"], "erreur :", e)
        if not items:
            prev = next((x for x in (store.previous("creators.json", None) or []) if x.get("id") == c["id"]), None)
            items = prev["items"] if prev else []
        try:
            cur = jget(c["url"] + "/cart.js", headers=CS_UA, tries=1).get("currency", "EUR")
        except Exception:
            cur = "EUR"
        cards = []
        if c.get("cards_page"):
            try:
                import html as _h
                pg = urllib.request.urlopen(urllib.request.Request(c["url"] + c["cards_page"], headers={"User-Agent": CS_UA["User-Agent"]}), timeout=60).read().decode("utf-8", "replace")
                for m in re.findall(r"data-metafields='(\{.*?\})'", pg, re.S):
                    try:
                        d = json.loads(_h.unescape(m))
                    except Exception:
                        continue
                    img = (d.get("image") or "").split("?")[0]
                    if not img or img.rsplit("/", 1)[-1] in SKIP_CARD_IMG:
                        continue
                    if img.startswith("//"):
                        img = "https:" + img
                    se = d.get("saison")
                    se = (str(int(se)) if float(se) == int(float(se)) else str(se)) if se not in (None, "") else ""
                    stats = "/".join(str(d.get(k)) for k in ("attaque", "valeur", "defense") if d.get(k) is not None)
                    cards.append([d.get("title") or "", img, d.get("rarete") or "", se, ", ".join(d.get("classes") or []), stats, (d.get("description") or "")[:300]])
            except Exception as e:
                log("Cartes", c["name"], "erreur :", e)
            if not cards:
                prev = next((x for x in (store.previous("creators.json", None) or []) if x.get("id") == c["id"]), None)
                cards = (prev or {}).get("cards", [])
            log(f"Cartes {c['name']} : {len(cards)}")
        out.append({**c, "currency": cur, "items": items, "cards": cards})
        log(f"Créateur {c['name']} : {len(items)} produits")
    store.write("creators.json", out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site/data")
    ap.add_argument("--prev", default="")
    a = ap.parse_args()
    store = Store(a.out, a.prev)
    t0 = time.time()
    video_games(store)
    nintendo(store)
    figurines(store)
    figurines_premium(store)
    blindbox(store)
    goodies(store)
    creators(store)
    log(f"Terminé en {int(time.time() - t0)} s")


if __name__ == "__main__":
    sys.exit(main())
