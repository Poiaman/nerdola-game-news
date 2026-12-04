"""Monta a edicao semanal: 1 mensagem limpa (sem links) + 1 mensagem com o link da pagina completa."""
import datetime as dt
import logging

from . import deals, events, links, releases, watch
from .common import brl, fmt_day, week_of

log = logging.getLogger(__name__)
TOP_RELEASES = 10
TOP_FEATURED = 5
TOP_RATED = 3
TOP_EVENTS = 5


def _safe(name, fn, *args):
    try:
        return fn(*args)
    except Exception:
        log.exception("secao %s falhou", name)
        return None


def _when(e):
    end = e.get("end")
    return f"{e['date']:%d} a {end:%d/%m}" if end and end != e["date"] else fmt_day(e["date"])


def build(day):
    start, end = week_of(day)
    rel = _safe("lancamentos", releases.week_releases, start, end)
    d = _safe("steam", deals.steam_deals)
    big = _safe("grandes eventos", events.big_events, day) or []
    found = _safe("sympla", events.sympla, day, day + dt.timedelta(days=30)) or []
    picked = sorted(_safe("filtro", events.ai_filter, found) or [], key=lambda e: e["date"])
    top_ev = _safe("top eventos", events.top_events, picked, big, day, TOP_EVENTS) or []
    top_rel = [g for g in (rel or []) if g["hype"] > 0][:TOP_RELEASES]

    s = [f"🎮 *NERDOLA GAME NEWS*", f"_semana de {start:%d/%m} a {end:%d/%m}_", "", f"🚀 *LANÇAMENTOS — TOP {TOP_RELEASES}*"]
    if rel is None:
        s.append("_Não consegui buscar os lançamentos desta vez._")
    elif not top_rel:
        s.append("Nenhum lançamento de destaque nesta semana.")
    # agrupado por dia; dentro do dia, do mais aguardado para o menos
    for d_ in sorted({g["date"] for g in top_rel}):
        s += ["", f"📅 *{fmt_day(d_).upper()}*"]
        s += [f"• *{g['name']}*\n   _{', '.join(sorted(g['plats']))}_" for g in top_rel if g["date"] == d_]

    s += ["", "", "💸 *PROMOÇÕES STEAM*"]
    if d is None:
        s.append("_Não consegui buscar as promoções desta vez._")
    else:
        featured, rated = d
        deal = lambda g: f"• *{g['name']}*\n   R$ {brl(g['price'])} _(-{g['pct']}%)_"
        s += ["", "_Destaques:_"] + [deal(g) for g in featured[:TOP_FEATURED]]
        if rated:
            s += ["", "_Muito bem avaliados:_"] + [deal(g) for g in rated[:TOP_RATED]]

    s += ["", "", f"🕹️ *EVENTOS — TOP {TOP_EVENTS}*", ""]
    if not top_ev:
        s.append("Não achei eventos na região nos próximos 30 dias.")
    for e in top_ev:
        now = "  ⬅️ esta semana!" if e["date"] <= end and (e.get("end") or e["date"]) >= day else ""
        s.append(f"• *{e['name']}*\n   _{_when(e)} · {e['city']}_{now}")

    watched = _safe("monitorados", watch.section, "👀 *MONITORADOS*")
    if watched:
        s += ["", "", watched, "_🔥 = perto do menor preço da história_"]
    s += ["", "", watch.COMMANDS_HELP]
    main_msg = "\n".join(s)

    page = _safe("pagina", links.write_page, day, start, end, rel or [], top_rel, *(d or ([], [])), picked, big, top_ev)
    if not page:
        return [main_msg]
    short = links.shorten(page, f"{start:%d%m}")
    return [main_msg, f"🔗 *Detalhes e lista completa:*\n{short}"]
