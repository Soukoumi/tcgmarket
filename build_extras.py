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
import argparse
import re
import sys
import time
from collections import Counter

from build import Store, jget, log

CS = "https://www.cheapshark.com/api/1.0/"
CS_UA = {"User-Agent": "TCGMarket-site/1.0 (price comparison hobby site)"}
TCGCSV = "https://tcgcsv.com/tcgplayer"


def cs(path):
    time.sleep(1.2)  # CheapShark demande de rester raisonnable
    return jget(CS + path, headers=CS_UA, tries=3)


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site/data")
    ap.add_argument("--prev", default="")
    a = ap.parse_args()
    store = Store(a.out, a.prev)
    t0 = time.time()
    video_games(store)
    figurines(store)
    log(f"Terminé en {int(time.time() - t0)} s")


if __name__ == "__main__":
    sys.exit(main())
