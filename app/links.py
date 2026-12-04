"""Pagina web da edicao (servida pela porta 8000 do container) + links curtos opcionais (encurtador proprio)."""
import html
import logging
import os
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import requests

from .common import DATA_DIR, brl, fmt_day

log = logging.getLogger(__name__)
PAGES_DIR = os.path.join(DATA_DIR, "pages")
PUBLIC_BASE = os.environ.get("PAGES_PUBLIC_BASE", "http://localhost:3022").rstrip("/")
SHORT_URL_API = os.environ.get("SHORT_URL_API", "")
SHORT_URL_KEY = os.environ.get("SHORT_URL_KEY", "")
SHORT_PREFIX = os.environ.get("SHORT_PREFIX", "g")


def shorten(long_url, slug):
    """Link curto com prefixo proprio (g-lanc-0510). Se o nome ja existir, tenta g-lanc-0510-2, -3..."""
    if not SHORT_URL_API:  # sem encurtador: usa o link completo
        return long_url
    for n in range(1, 10):
        custom = f"{SHORT_PREFIX}-{slug}" + (f"-{n}" if n > 1 else "")
        try:
            r = requests.post(SHORT_URL_API, headers={"x-api-key": SHORT_URL_KEY}, timeout=20,
                              json={"longUrl": long_url, "custom": custom})
            if r.status_code == 409:
                continue
            r.raise_for_status()
            return r.json()["shortUrl"]
        except Exception as e:
            log.warning("encurtador falhou: %s", e)
            break
    return long_url


def _card(title, sub, url, image, kind="cover", icon="🎮"):
    img = f'<img class="{kind}" src="{html.escape(image)}" alt="" loading="lazy">' if image else f'<div class="noimg">{icon}</div>'
    inner = f'{img}<div><b title="{html.escape(title)}">{html.escape(title)}</b><small>{sub}</small></div>'
    return f'<a class="card" href="{html.escape(url)}" target="_blank" rel="noopener">{inner}</a>' if url else \
        f'<div class="card">{inner}</div>'


CSS = """
:root{--bg:#f4f5f8;--fg:#15171a;--card:#fff;--muted:#5f6670;--accent:#6d28d9;--line:#e1e4ea;--chip:#efe9fd}
@media (prefers-color-scheme:dark){:root{--bg:#0f1116;--fg:#eceef1;--card:#1a1d24;--muted:#9aa2ad;--accent:#a78bfa;--line:#2a2e38;--chip:#2a2340}}
*{box-sizing:border-box}html{scroll-padding-top:70px}
body{margin:0;font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:var(--bg);color:var(--fg)}
header{position:sticky;top:0;z-index:5;background:var(--bg);border-bottom:1px solid var(--line)}
.bar{max-width:1180px;margin:0 auto;padding:12px 16px;display:flex;flex-wrap:wrap;gap:6px 18px;align-items:baseline}
.bar b{font-size:1.15rem}.bar span{color:var(--muted)}nav{display:flex;gap:8px;flex-wrap:wrap;margin-left:auto}
nav a{background:var(--chip);color:var(--accent);padding:4px 12px;border-radius:999px;font-weight:600;text-decoration:none;font-size:.9rem}
main{max-width:1180px;margin:0 auto;padding:8px 16px 60px}
h2{margin:1.6em 0 .4em;font-size:1.35rem}h3{font-size:.95rem;color:var(--muted);margin:1.4em 0 .5em;text-transform:uppercase;letter-spacing:.04em}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:10px}
.card{display:flex;gap:12px;align-items:center;background:var(--card);border:1px solid var(--line);border-radius:12px;
padding:10px;color:inherit;text-decoration:none;min-width:0;transition:border-color .15s,transform .15s}
a.card:hover{border-color:var(--accent);transform:translateY(-1px)}
.card img{flex:none;border-radius:8px;object-fit:cover;background:var(--line)}
.cover{width:60px;height:80px}.wide{width:140px;height:65px}
.noimg{flex:none;width:44px;height:44px;border-radius:8px;display:grid;place-items:center;background:var(--chip);font-size:1.3rem}
.card div{min-width:0}.card b{display:block;overflow:hidden;text-overflow:ellipsis}
.card small{display:block;color:var(--muted);font-size:.85rem}.price{color:var(--accent);font-weight:700}
footer{color:var(--muted);font-size:.8rem;margin-top:3em}
@media (max-width:520px){.grid{grid-template-columns:1fr}.wide{width:96px;height:45px}nav{margin-left:0}}
"""


def write_page(day, start, end, releases, top_rel, featured, rated, events, big, top_ev):
    """Gera a pagina e devolve a URL publica."""
    grid = lambda cards: "<div class='grid'>" + "".join(cards) + "</div>"
    deal = lambda g: _card(g["name"], f"<span class='price'>R$ {brl(g['price'])}</span> · -{g['pct']}%",
                           g["url"], g.get("image"), kind="wide")
    game = lambda g, with_day=False: _card(
        g["name"], (f"{fmt_day(g['date'])} · " if with_day else "") + html.escape(", ".join(sorted(g["plats"])))
        + (f" · 🔥 {g['hype']}" if g["hype"] else ""), g.get("url"), g.get("image"))
    title = f"Nerdola Game News — semana de {start:%d/%m} a {end:%d/%m}"
    desc = "Lançamentos da semana, promoções da Steam e eventos geek em SP e região."
    og_img = next((g["image"] for g in top_rel if g.get("image")), "")
    out = [f"<!doctype html><html lang='pt-br'><head><meta charset='utf-8'><meta name='viewport' "
           f"content='width=device-width,initial-scale=1'><title>{html.escape(title)}</title>"
           f"<meta property='og:title' content='{html.escape(title)}'>"
           f"<meta property='og:description' content='{html.escape(desc)}'>"
           f"<meta property='og:type' content='website'>"
           + (f"<meta property='og:image' content='{html.escape(og_img)}'>" if og_img else "")
           + f"<style>{CSS}</style></head><body><header><div class='bar'><b>🎮 Nerdola Game News</b>"
           f"<span>semana de {start:%d/%m} a {end:%d/%m}</span>"
           "<nav><a href='#lancamentos'>🚀 Lançamentos</a><a href='#promocoes'>💸 Promoções</a>"
           "<a href='#eventos'>🕹️ Eventos</a></nav></div></header><main>"]

    out.append(f"<h2 id='lancamentos'>🚀 Lançamentos da semana <small>({len(releases)})</small></h2>")
    if top_rel:
        out.append(f"<h3>⭐ Top {len(top_rel)} mais aguardados</h3>")
        out.append(grid(game(g, with_day=True) for g in top_rel))
    for d in sorted({g["date"] for g in releases}):
        out.append(f"<h3>{fmt_day(d)}</h3>")
        out.append(grid(game(g) for g in sorted((g for g in releases if g["date"] == d), key=lambda g: -g["hype"])))

    out.append("<h2 id='promocoes'>💸 Promoções Steam</h2><h3>Destaques</h3>")
    out.append(grid(deal(g) for g in featured))
    out.append("<h3>Muito bem avaliados em promoção</h3>")
    out.append(grid(deal(g) for g in rated))

    out.append("<h2 id='eventos'>🕹️ Eventos geek em SP e região</h2>")
    if top_ev:
        out.append(f"<h3>⭐ Top {len(top_ev)}</h3>")
        out.append(grid(_card(e["name"], f"{fmt_day(e['date'])}" + (f" a {e['end']:%d/%m}" if e.get("end") and e["end"] != e["date"] else "")
                              + f" · {html.escape(e['city'] or '')}", e.get("url"), None,
                              icon="🌟" if e.get("big") else "📅") for e in top_ev))
    if big:
        out.append("<h3>Grandes eventos</h3>")
        cards = []
        for b in big:
            when = f"{b['start']:%d/%m} a {b['end']:%d/%m}" if b["start"] != b["end"] else fmt_day(b["start"])
            cards.append(_card(b["label"], f"{when} · {html.escape(b.get('city') or '')}", b.get("url"), None, icon="🌟"))
        out.append(grid(cards))
    if events:
        out.append("<h3>Todos dos próximos 30 dias</h3>")
        out.append(grid(_card(e["name"], f"{fmt_day(e['date'])} · {html.escape(e['city'])}<br>{html.escape(e['place'])}",
                              e["url"], None, icon="📅") for e in events))
    out.append("<footer>Fontes: IGDB, Steam, Sympla e buscas na web. Gerado pelo Nerdola.</footer></main></body></html>")
    os.makedirs(PAGES_DIR, exist_ok=True)
    name = f"{start:%Y-%m-%d}.html"
    with open(os.path.join(PAGES_DIR, name), "w", encoding="utf-8") as f:
        f.write("\n".join(out))
    return f"{PUBLIC_BASE}/{name}"


def serve(port=8000):
    os.makedirs(PAGES_DIR, exist_ok=True)
    handler = partial(SimpleHTTPRequestHandler, directory=PAGES_DIR)
    handler.log_message = lambda *a: None
    server = ThreadingHTTPServer(("0.0.0.0", port), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log.info("paginas em :%d", port)
