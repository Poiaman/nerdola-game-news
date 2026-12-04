"""Lancamentos da semana via IGDB (Twitch), ordenados por hype."""
import datetime as dt
import time

import requests

SECRETS = "/secrets/igdb.env"
# IGDB game_type: 0 jogo, 4 expansao standalone, 8 remake, 9 remaster, 10 expanded, 11 port
GAME_TYPES = {0, 4, 8, 9, 10, 11}
PLATFORMS = {"Series X|S": "Xbox", "XONE": "Xbox One", "PC": "PC", "PS5": "PS5", "PS4": "PS4", "Switch": "Switch",
             "Switch 2": "Switch 2", "Mac": "Mac", "Linux": "Linux", "Android": "Android", "iOS": "iOS"}
_token = {"value": None, "exp": 0}


def _creds():
    env = dict(line.split("=", 1) for line in open(SECRETS).read().split() if "=" in line)
    return env["TWITCH_CLIENT_ID"], env["TWITCH_CLIENT_SECRET"]


def _query(endpoint, body):
    cid, secret = _creds()
    if time.time() > _token["exp"] - 3600:
        r = requests.post("https://id.twitch.tv/oauth2/token", timeout=30, params={
            "client_id": cid, "client_secret": secret, "grant_type": "client_credentials"})
        r.raise_for_status()
        _token.update(value=r.json()["access_token"], exp=time.time() + r.json()["expires_in"])
    r = requests.post(f"https://api.igdb.com/v4/{endpoint}", data=body, timeout=30,
                      headers={"Client-ID": cid, "Authorization": f"Bearer {_token['value']}"})
    r.raise_for_status()
    return r.json()


def week_releases(start, end):
    """Todos os jogos da semana, do mais aguardado (hype) para o menos."""
    t0 = int(dt.datetime.combine(start, dt.time(), tzinfo=dt.timezone.utc).timestamp())
    t1 = int(dt.datetime.combine(end + dt.timedelta(days=1), dt.time(), tzinfo=dt.timezone.utc).timestamp())
    # O IGDB devolve no maximo 500 por chamada e uma semana pode ter mais de 1.000 registros: busca em paginas
    rows, offset = [], 0
    while True:
        page = _query("release_dates", f"""fields date, game.name, game.hypes, game.game_type, game.url,
            game.cover.image_id, platform.abbreviation; where date >= {t0} & date < {t1};
            sort id asc; limit 500; offset {offset};""")
        rows += page
        if len(page) < 500:
            break
        offset += 500
    games = {}
    for r in rows:
        g = r.get("game") or {}
        if not g.get("name") or g.get("game_type", 0) not in GAME_TYPES:
            continue
        cover = (g.get("cover") or {}).get("image_id")
        e = games.setdefault(g["name"], {
            "name": g["name"], "hype": g.get("hypes") or 0, "plats": set(), "date": None, "url": g.get("url"),
            "image": f"https://images.igdb.com/igdb/image/upload/t_cover_big/{cover}.jpg" if cover else None})
        abbr = (r.get("platform") or {}).get("abbreviation")
        if abbr:
            e["plats"].add(PLATFORMS.get(abbr, abbr))
        day = dt.datetime.fromtimestamp(r["date"], dt.timezone.utc).date()
        e["date"] = min(filter(None, [e["date"], day]))
    return sorted(games.values(), key=lambda e: (-e["hype"], e["name"]))
