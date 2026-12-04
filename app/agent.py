"""IA com ferramentas: o Claude pode pesquisar na web (SearXNG) e ler paginas antes de decidir."""
import html
import json
import logging
import os
import re

import requests

from .common import UA, claude_create, first_json, json_format

log = logging.getLogger(__name__)
SEARXNG_URL = os.environ.get("SEARXNG_URL", "http://host.docker.internal:8890").rstrip("/")
MAX_STEPS = 5

TOOLS = [
    {"name": "pesquisar", "description": "Pesquisa na internet e devolve os principais resultados (título, link, trecho).",
     "strict": True,
     "input_schema": {"type": "object", "properties": {"consulta": {"type": "string", "description": "texto da busca"}},
                      "required": ["consulta"], "additionalProperties": False}},
    {"name": "ler_pagina", "description": "Abre um link e devolve o texto principal da página.",
     "strict": True,
     "input_schema": {"type": "object", "properties": {"link": {"type": "string"}}, "required": ["link"],
                      "additionalProperties": False}},
]


def search(query, n=6):
    r = requests.get(f"{SEARXNG_URL}/search", params={"q": query, "format": "json", "language": "pt-BR"}, timeout=40)
    r.raise_for_status()
    return [{"titulo": x.get("title", ""), "link": x.get("url", ""), "trecho": (x.get("content") or "")[:300]}
            for x in r.json().get("results", [])[:n]]


def read_page(url, limit=3000):
    page = requests.get(url, headers=UA, timeout=30).text
    page = re.sub(r"<script.*?</script>|<style.*?</style>|<nav.*?</nav>|<footer.*?</footer>", " ", page, flags=re.S | re.I)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", page)).split())[:limit]


def _run_tool(block):
    """Executa uma chamada de ferramenta e devolve o bloco tool_result."""
    try:
        if block.name == "pesquisar":
            out, err = json.dumps(search(block.input["consulta"]), ensure_ascii=False), False
        elif block.name == "ler_pagina":
            out, err = read_page(block.input["link"]), False
        else:
            out, err = f"ferramenta desconhecida: {block.name}", True
    except Exception as e:
        out, err = f"erro: {e}", True
    return {"type": "tool_result", "tool_use_id": block.id, "content": out or "(vazio)", "is_error": err}


def investigate(system, user, schema, label=""):
    """Deixa a IA pesquisar/ler quantas vezes precisar (ate MAX_STEPS) e depois responder no formato `schema`."""
    messages = [{"role": "user", "content": user}]
    for _ in range(MAX_STEPS):
        msg = claude_create(system=system, messages=messages, tools=TOOLS, output_config={"effort": "low"})
        messages.append({"role": "assistant", "content": msg.content})
        calls = [b for b in msg.content if b.type == "tool_use"]
        if msg.stop_reason != "tool_use" or not calls:
            break
        for b in calls:
            log.info("agente[%s] %s(%s)", label, b.name, b.input)
        messages.append({"role": "user", "content": [_run_tool(b) for b in calls]})
    if messages[-1]["role"] == "user":
        # parou no limite de passos com resultados pendentes: entrega-os junto do pedido final
        messages[-1]["content"].append({"type": "text", "text": "Com base no que você apurou, responda agora no formato JSON pedido."})
    else:
        messages.append({"role": "user", "content": "Com base no que você apurou, responda agora no formato JSON pedido."})
    final = claude_create(system=system, messages=messages, tools=TOOLS, tool_choice={"type": "none"},
                          output_config=json_format(schema))
    return first_json(final)
