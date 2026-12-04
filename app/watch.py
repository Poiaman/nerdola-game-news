"""Monitoramento de precos pedido pelo grupo: /monitorar, /remover, /monitorados.

Checagem diaria silenciosa; avisa no grupo so quando:
- 🚨 o preco fica ABAIXO do menor preco historico (raro)
- 🏷️ o jogo entra em promocao (uma vez por promocao)
"""
import datetime as dt
import json
import logging
import os
import re
import threading
import time

from . import itad
from .common import DATA_DIR, brl, llm_json, norm, today

log = logging.getLogger(__name__)

LIMIT = int(os.environ.get("WATCH_LIMIT", "10"))
MIN_SALE_CUT = int(os.environ.get("WATCH_MIN_CUT", "10"))  # % minimo para contar como promocao
NEAR_LOW = 1.10  # ate 10% acima do minimo historico = "perto do minimo"
PENDING_TTL = 300
STATE = os.path.join(DATA_DIR, "watchlist.json")

COMMANDS_HELP = ("🤖 *Monitore preços com o Nerdola:*\n"
                 "/monitorar _nome do jogo_ — aviso quando entrar em promoção\n"
                 "/remover _nome do jogo_\n"
                 "/monitorados — lista o que está sendo acompanhado")

_lock = threading.Lock()
_pending = {}  # remetente -> {"options": [...], "expires": ts}


def _load():
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {"games": []}


def _save(state):
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


def _date_br(iso):
    return dt.date.fromisoformat(iso).strftime("%d/%m/%Y")


def _price_line(best):
    if not best:
        return "ainda sem preço nas lojas"
    cut = f" _(-{best['cut']}%)_" if best["cut"] else ""
    return f"R$ {brl(best['price'])} na {best['shop']}{cut}"


def _low_line(low):
    return f"R$ {brl(low['price'])} na {low['shop']} em {_date_br(low['date'])}" if low else "sem histórico"


# ---------- interpretacao do nome ----------

CLEAN_SCHEMA = {"type": "object", "properties": {"titulo": {"type": "string"}}, "required": ["titulo"]}
CLEAN_SYSTEM = ("Você recebe o que alguém digitou para monitorar o preço de um jogo. Devolva só o nome oficial do jogo, "
                "como aparece nas lojas. Expanda abreviações muito conhecidas (sotf = Sons of the Forest, gta 5 = Grand "
                "Theft Auto V, rdr2 = Red Dead Redemption 2). Corrija erros de digitação óbvios. Não invente jogos: na "
                "dúvida, devolva o texto como veio, sem palavras como 'jogo', 'monitorar', 'preço'.")
PICK_SCHEMA = {"type": "object", "properties": {"indice": {"type": "integer"}}, "required": ["indice"]}


def _clean(text):
    try:
        return llm_json(CLEAN_SYSTEM, text, CLEAN_SCHEMA)["titulo"].strip() or text
    except Exception:
        log.exception("llm falhou limpando nome")
        return text


def _relevant(query, title):
    """Pelo menos metade das palavras do pedido aparecem no titulo (descarta resultados aleatorios da busca)."""
    words = [w for w in norm(query).split() if len(w) > 2 or w.isdigit()]
    have = set(norm(title).split())
    return bool(words) and sum(w in have for w in words) * 2 >= len(words)


def _candidates(text):
    cleaned = _clean(text)
    found = [g for g in itad.search(cleaned) if _relevant(cleaned, g["title"])]
    if not found and norm(cleaned) != norm(text):
        found = [g for g in itad.search(text) if _relevant(text, g["title"])]
    exact = [g for g in found if norm(g["title"]) == norm(cleaned)]
    return cleaned, (exact[:1] if exact else found)


# ---------- comandos ----------

def _add(game, who):
    """Adiciona o jogo escolhido e devolve a mensagem de confirmacao."""
    with _lock:
        state = _load()
        if any(g["id"] == game["id"] for g in state["games"]):
            return f"👀 *{game['title']}* já está sendo monitorado."
        if len(state["games"]) >= LIMIT:
            names = ", ".join(g["title"] for g in state["games"])
            return f"⚠️ Já temos {LIMIT} jogos monitorados (o limite). Remova um com /remover antes.\n_{names}_"
    best = itad.prices([game["id"]])[game["id"]]["best"]
    low = itad.history_low([game["id"]])[game["id"]]
    entry = {"id": game["id"], "title": game["title"], "added_by": who, "added_at": today().isoformat(),
             "low": low, "alerted": bool(best and best["cut"] >= MIN_SALE_CUT), "had_price": bool(best)}
    with _lock:
        state = _load()
        state["games"].append(entry)
        _save(state)
    msg = [f"✅ *{game['title']}* adicionado ao monitoramento!", f"💰 Agora: {_price_line(best)}",
           f"📉 Menor preço já visto: {_low_line(low)}"]
    if best and low and best["price"] <= low["price"] + 0.01:
        msg.append("🔥 _Está no menor preço da história agora!_")
    msg.append(f"\n_Aviso aqui quando entrar em promoção. ({len(state['games'])}/{LIMIT})_")
    return "\n".join(msg)


def monitor(text, sender, who):
    if not text:
        return "Use assim: /monitorar _nome do jogo_"
    cleaned, found = _candidates(text)
    if not found:
        return f"🤔 Não achei nenhum jogo chamado *{cleaned}*. Confere o nome?"
    if len(found) == 1:
        return _add(found[0], who)
    options = found[:3]
    _pending[sender] = {"options": options, "expires": time.time() + PENDING_TTL}
    lines = [f"{i}. {g['title']}" for i, g in enumerate(options, 1)]
    return "🤔 Qual deles?\n" + "\n".join(lines) + "\n\n_Responda só com o número._"


def choose(number, sender, who):
    p = _pending.get(sender)
    if not p or p["expires"] < time.time() or not 1 <= number <= len(p["options"]):
        return None
    _pending.pop(sender, None)
    return _add(p["options"][number - 1], who)


def remove(text):
    with _lock:
        state = _load()
    games = state["games"]
    if not games:
        return "Não há jogos monitorados."
    q = norm(text)
    match = [g for g in games if norm(g["title"]) == q] or [g for g in games if q and q in norm(g["title"])]
    if len(match) != 1:
        listing = "\n".join(f"{i}. {g['title']}" for i, g in enumerate(games))
        try:
            i = llm_json("Escolha na lista o jogo a que a pessoa se refere. Responda o índice, ou -1 se nenhum.",
                         f"Lista:\n{listing}\n\nPedido: {text}", PICK_SCHEMA)["indice"]
            match = [games[i]] if 0 <= i < len(games) else []
        except Exception:
            log.exception("llm falhou no remover")
            match = []
    if not match:
        return f"🤔 Não achei *{text}* na lista. Veja os monitorados com /monitorados"
    with _lock:
        state = _load()
        state["games"] = [g for g in state["games"] if g["id"] != match[0]["id"]]
        _save(state)
    return f"🗑️ *{match[0]['title']}* removido do monitoramento. ({len(state['games'])}/{LIMIT})"


def section(header):
    """Lista atual com precos (usada no /monitorados e no resumo semanal). None se nao houver jogos."""
    games = _load()["games"]
    if not games:
        return None
    now = itad.prices([g["id"] for g in games])
    lines = [header]
    for g in games:
        best = now.get(g["id"], {}).get("best")
        low = g.get("low")
        fire = " 🔥" if best and low and best["price"] <= low["price"] * NEAR_LOW else ""
        lines.append(f"• *{g['title']}*{fire}\n   {_price_line(best)}"
                     + (f"\n   _mínimo: R$ {brl(low['price'])} na {low['shop']}_" if low else ""))
    return "\n".join(lines)


def list_text():
    s = section(f"👀 *MONITORADOS* ({len(_load()['games'])}/{LIMIT})")
    return (s + "\n\n🔥 = perto do menor preço da história") if s else "Nenhum jogo monitorado ainda.\n\n" + COMMANDS_HELP


# ---------- checagem diaria ----------

def daily_check():
    """Atualiza precos; devolve as mensagens de aviso para o grupo (pode ser vazio)."""
    with _lock:
        state = _load()
    if not state["games"]:
        return []
    ids = [g["id"] for g in state["games"]]
    now, lows = itad.prices(ids), itad.history_low(ids)
    alerts = []
    for g in state["games"]:
        best = now.get(g["id"], {}).get("best")
        old_low = g.get("low")
        if best and not g.get("had_price"):
            alerts.append(f"🆕 *{g['title']}* já está à venda!\n💰 {_price_line(best)}\n🔗 {best['url']}")
        g["had_price"] = g.get("had_price") or bool(best)
        on_sale = bool(best and best["cut"] >= MIN_SALE_CUT)
        record = bool(best and old_low and best["price"] < old_low["price"] - 0.01)
        if record:
            alerts.append("🚨🚨🚨 *MENOR PREÇO DA HISTÓRIA!* 🚨🚨🚨\n\n"
                          f"🎮 *{g['title']}*\n💰 *R$ {brl(best['price'])}* na {best['shop']} _(-{best['cut']}%)_\n"
                          f"📉 Recorde anterior: R$ {brl(old_low['price'])} ({_date_br(old_low['date'])})\n\n"
                          f"🔗 {best['url']}")
            g["alerted"] = True
        elif on_sale and not g.get("alerted"):
            tie = " — *igualou o menor preço já visto!* 🔥" if old_low and best["price"] <= old_low["price"] + 0.01 else ""
            low_txt = f"\n📉 Mínimo histórico: {_low_line(old_low)}" if old_low and not tie else ""
            alerts.append(f"🏷️ *{g['title']}* entrou em promoção{tie}\n💰 R$ {brl(best['price'])} na {best['shop']}"
                          f" _(-{best['cut']}%, de R$ {brl(best['regular'])})_{low_txt}\n🔗 {best['url']}")
            g["alerted"] = True
        elif not on_sale:
            g["alerted"] = False
        g["low"] = lows.get(g["id"]) or old_low
    with _lock:
        fresh = _load()
        by_id = {g["id"]: g for g in state["games"]}
        fresh["games"] = [by_id.get(g["id"], g) for g in fresh["games"]]  # preserva add/remove feitos no meio
        _save(fresh)
    log.info("checagem de precos: %d jogos, %d avisos", len(ids), len(alerts))
    return alerts


# ---------- mensagens do WhatsApp ----------

CMD = re.compile(r"^\s*/(monitorar|remover|monitorados)\b\s*(.*)$", re.I | re.S)


def handle(text, sender, who):
    """Resposta para uma mensagem do grupo, ou None se nao for com o Nerdola Games."""
    m = CMD.match(text or "")
    if m:
        cmd, arg = m.group(1).lower(), m.group(2).strip()
        if cmd == "monitorar":
            return monitor(arg, sender, who)
        if cmd == "remover":
            return remove(arg) if arg else "Use assim: /remover _nome do jogo_"
        return list_text()
    if re.fullmatch(r"\s*[1-5]\s*", text or ""):
        return choose(int(text), sender, who)
    return None
