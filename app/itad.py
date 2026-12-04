"""IsThereAnyDeal: busca de jogos, precos atuais e menor preco historico no Brasil (todas as lojas)."""
import datetime as dt

import requests

SECRETS = "/secrets/itad.env"
BASE = "https://api.isthereanydeal.com"
HEADERS = {"User-Agent": "NerdolaGames/1.0 (homelab)"}


def _key():
    env = dict(line.split("=", 1) for line in open(SECRETS).read().split() if "=" in line)
    return env["ITAD_API_KEY"]


def _call(path, body=None, **params):
    params = {"key": _key(), **params}
    if body is None:
        r = requests.get(BASE + path, params=params, headers=HEADERS, timeout=30)
    else:
        r = requests.post(BASE + path, params=params, json=body, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r.json()


def search(title, n=5):
    """Candidatos [{id, title}] priorizando jogos (sem DLC/pacotes)."""
    items = _call("/games/search/v1", title=title, results=15)
    games = [i for i in items if i.get("type") == "game"] or items
    return [{"id": i["id"], "title": i["title"]} for i in games[:n]]


def prices(ids):
    """{id: {"best": deal mais barato ou None, "on_sale": melhor deal com desconto ou None}}."""
    out = {}
    for item in _call("/games/prices/v3", list(ids), country="BR"):
        deals = [{"shop": d["shop"]["name"], "price": d["price"]["amount"], "regular": d["regular"]["amount"],
                  "cut": d["cut"], "url": d["url"]} for d in item.get("deals") or []]
        deals.sort(key=lambda d: (d["price"], -d["cut"]))
        out[item["id"]] = {"best": deals[0] if deals else None}
    return out


def history_low(ids):
    """{id: {"price", "shop", "date"} ou None} - menor preco ja registrado no Brasil, qualquer loja."""
    out = {}
    for item in _call("/games/historylow/v1", list(ids), country="BR"):
        low = item.get("low")
        out[item["id"]] = None if not low else {
            "price": low["price"]["amount"], "shop": low["shop"]["name"],
            "date": dt.datetime.fromisoformat(low["timestamp"]).date().isoformat()}
    return out
