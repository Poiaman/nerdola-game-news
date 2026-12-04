"""Promocoes da Steam em reais (endpoints publicos da loja)."""
import re

from .common import http_get


def _app_url(appid):
    return f"https://store.steampowered.com/app/{appid}/"


def _price(appid):
    data = http_get(f"https://store.steampowered.com/api/appdetails?appids={appid}&cc=br&filters=price_overview").json()
    p = (data.get(str(appid), {}).get("data") or {}).get("price_overview")
    if p and p.get("discount_percent"):
        return p["discount_percent"], p["final"] / 100
    return None


def steam_deals(n_rated=30):
    """(destaques da Steam, jogos muito bem avaliados em promocao) - listas completas para a pagina."""
    featured, seen = [], set()
    for i in http_get("https://store.steampowered.com/api/featuredcategories?cc=br&l=portuguese").json()["specials"]["items"]:
        if i["name"] in seen or not i.get("discount_percent"):
            continue
        seen.add(i["name"])
        featured.append({"name": i["name"], "pct": i["discount_percent"], "price": i["final_price"] / 100,
                         "url": _app_url(i["id"]), "image": i.get("header_image") or i.get("small_capsule_image")})
    rated = []
    items = http_get("https://store.steampowered.com/search/results/?specials=1&cc=br&l=portuguese&json=1"
                     "&count=60&sort_by=Reviews_DESC").json()["items"]
    for i in items:
        if len(rated) >= n_rated or i["name"] in seen:
            continue
        m = re.search(r"/apps/(\d+)/", i.get("logo", ""))
        price = _price(m.group(1)) if m else None
        if price:
            seen.add(i["name"])
            rated.append({"name": i["name"], "pct": price[0], "price": price[1], "url": _app_url(m.group(1)),
                          "image": i.get("logo")})
    return featured, rated
