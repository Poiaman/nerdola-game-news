import csv
import datetime as dt
import json
import logging
import os
import re
import threading
import time
import unicodedata
from zoneinfo import ZoneInfo

import anthropic
import requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

TZ = ZoneInfo("America/Sao_Paulo")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/128 Safari/537.36",
      "Accept-Language": "pt-BR,pt;q=0.9"}
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-haiku-5-5")
# US$ por milhao de tokens (entrada, saida)
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.0, 10.0), "claude-opus-5-5": (4.0, 20.0)}
USAGE_LOG = os.environ.get("USAGE_LOG", "/usage/nerdola-games.csv")
DATA_DIR = os.environ.get("DATA_DIR", "/data")
_client = None
_usage_lock = threading.Lock()

DIAS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
         "novembro", "dezembro"]


def today():
    return dt.datetime.now(TZ).date()


def edition_day():
    """Dia de referencia da edicao: no fim de semana ja olha para a semana seguinte."""
    d = today()
    return d + dt.timedelta(days=7 - d.weekday()) if d.weekday() >= 5 else d


def week_of(day):
    """Segunda a domingo da semana que contem `day`."""
    start = day - dt.timedelta(days=day.weekday())
    return start, start + dt.timedelta(days=6)


def fmt_day(d):
    return f"{DIAS[d.weekday()]} {d:%d/%m}"


def brl(v):
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def norm(text):
    text = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"\W+", " ", text).strip()


def http_get(url, **kw):
    r = requests.get(url, headers=UA, timeout=kw.pop("timeout", 40), **kw)
    r.raise_for_status()
    return r


def strict_schema(schema):
    """Structured outputs exige additionalProperties=false e todos os campos em required."""
    if isinstance(schema, dict):
        out = {k: strict_schema(v) for k, v in schema.items()}
        if out.get("type") == "object" and "properties" in out:
            out["additionalProperties"] = False
            out["required"] = list(out["properties"])
        return out
    if isinstance(schema, list):
        return [strict_schema(x) for x in schema]
    return schema


def claude():
    global _client
    if _client is None:
        _client = anthropic.Anthropic()
    return _client


def log_usage(msg, seconds):
    """Registra o custo no livro-caixa comum da API do Claude (lido pelo claude-credito)."""
    price_in, price_out = PRICES.get(msg.model, PRICES[CLAUDE_MODEL])
    cost = msg.usage.input_tokens / 1e6 * price_in + msg.usage.output_tokens / 1e6 * price_out
    with _usage_lock:
        new = not os.path.exists(USAGE_LOG)
        with open(USAGE_LOG, "a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["data", "modelo", "tokens_entrada", "tokens_saida", "custo_usd", "segundos"])
            w.writerow([dt.datetime.now(TZ).strftime("%Y-%m-%d %H:%M"), msg.model, msg.usage.input_tokens,
                        msg.usage.output_tokens, f"{cost:.6f}", round(seconds, 1)])


def claude_create(**kw):
    t0 = time.time()
    msg = claude().messages.create(model=CLAUDE_MODEL, max_tokens=4000, **kw)
    log_usage(msg, time.time() - t0)
    return msg


def json_format(schema):
    return {"effort": "low", "format": {"type": "json_schema", "schema": strict_schema(schema)}}


def first_json(msg):
    return json.loads(next(b.text for b in msg.content if b.type == "text"))


def llm_json(system, user, schema):
    msg = claude_create(system=system, messages=[{"role": "user", "content": user}], output_config=json_format(schema))
    return first_json(msg)
