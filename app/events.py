"""Eventos geek em SP e regiao: Sympla (filtrado pela IA) + grandes eventos anuais (Google News, data conferida)."""
import datetime as dt
import html
import json
import logging
import os
import re
import time
import urllib.parse

import requests

from . import agent
from .common import DATA_DIR, MESES, UA, http_get, llm_json, norm

log = logging.getLogger(__name__)

# cidades aceitas para os eventos do Sympla (SP e regiao) - troque pelas da sua regiao
REGIAO = {"sao paulo", "campinas", "jundiai", "sorocaba", "salto", "itu", "santo andre", "sao bernardo do campo",
          "sao caetano do sul", "guarulhos", "osasco", "barueri", "mogi das cruzes", "diadema", "santana de parnaiba",
          "cotia", "indaiatuba", "valinhos", "vinhedo", "americana", "sumare", "hortolandia", "paulinia", "itatiba",
          "atibaia", "braganca paulista", "votorantim", "itupeva", "louveira", "carapicuiba", "taboao da serra", "maua",
          "cabreuva", "porto feliz", "boituva", "tatui", "piracicaba", "limeira", "santos", "sao jose dos campos",
          "aruja", "suzano", "embu das artes", "cajamar", "franco da rocha", "caieiras", "mairipora", "jacarei"}

BIG_EVENTS = [  # grandes eventos acompanhados (edite a vontade): nome de busca, nome exibido
    ("CCXP", "CCXP"), ("Anime Friends", "Anime Friends"), ("Brasil Game Show", "Brasil Game Show (BGS)"),
    ("Retrocon", "Retrocon"), ("Canal 3 Expo", "Canal 3 Expo"), ("gamescom latam", "gamescom latam / BIG Festival"),
    ("Festival do Japão", "Festival do Japão"), ("Campinas Anime Fest", "Campinas Anime Fest"),
    ("Anime Arts Sorocaba", "Anime Arts (Sorocaba)"), ("ABC Geek Fair", "ABC Geek Fair"),
    ("Super Game Collection Show", "Super Game Collection Show"), ("Diversão Offline", "Diversão Offline"),
]

SEARCHES_PER_RUN = 2  # por dia; o DuckDuckGo bloqueia quem pesquisa muito em sequencia

SYMPLA_TERMS = ["retro games", "retrogames", "games", "geek", "anime", "cosplay", "otaku", "videogame", "arcade",
                "nerd", "board games", "card game", "comic", "fliperama", "e-sports", "anime fest", "geek fair",
                "game collection", "canal 3"]

PUBLICO = """O público é um grupo de amigos adultos fãs de videogames (atuais e retrô) que gostam também de anime,
cosplay, quadrinhos, board/card games e cultura pop geek. Eles querem saber de eventos cujo FOCO PRINCIPAL seja
isso: feiras e convenções geek, encontros de retrogames e colecionismo, campeonatos de games/e-sports/card games,
eventos de anime e cosplay, exposições de cultura pop. Também interessam encontros e mostras de jogos independentes
(meetups de desenvolvedores de games, game jams, exposição de jogos indie), mesmo que tenham palestras — o tema é
jogos. Eles NÃO querem festas, baladas, shows musicais ou eventos sociais em que o tema geek/Halloween é só
decoração — nem cursos pagos, palestras de negócios/tecnologia que não sejam sobre jogos, ou eventos infantis."""

TRIAGEM = PUBLICO + """

Etapa de TRIAGEM: você só vê o nome. Marque possivel=true se o evento PODE ter relação com o interesse do grupo
(na dúvida, true). Marque false só quando o nome deixa claro que é outra coisa."""

AVALIACAO = PUBLICO + """

Leia o nome e a descrição do evento. Primeiro descreva em poucas palavras o foco principal e o formato do evento
(feira, campeonato, festa, show, curso...). Depois diga se é essencialmente uma festa/balada/show.
Por fim dê uma nota de 0 a 10 para o quanto o evento interessa ao grupo (10 = imperdível, 7 = vale a pena,
abaixo de 6 = não interessa).
Diga também sua certeza: "alta" se a descrição deixa claro o que é o evento, "baixa" se a descrição está vazia,
é vaga, ou você está deduzindo pelo nome."""

AGENTE = PUBLICO + """

Você está avaliando um evento sobre o qual há dúvida. Use as ferramentas: pesquise o nome do evento (com a cidade
e o ano) e, se precisar, leia a página oficial ou a do ingresso. Descubra o que o evento realmente é antes de
decidir. Não chute. Depois informe o foco principal, o formato, se é festa/balada/show e a nota de 0 a 10."""

DESC_CACHE = os.path.join(DATA_DIR, "sympla_desc.json")
EVAL_CACHE = os.path.join(DATA_DIR, "sympla_eval.json")
MIN_NOTA = 7


def _description(url, cache):
    """Texto da 'Descrição do evento' na pagina da Sympla (guardado em cache)."""
    if url not in cache:
        try:
            page = http_get(url).text
            i = page.find("Descrição do evento")
            chunk = page[i:i + 25000] if i >= 0 else ""
            chunk = re.sub(r"<script.*?</script>|<style.*?</style>", " ", chunk, flags=re.S)
            text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", chunk)).split())
            text = text.replace("Descrição do evento", "", 1).split("Política do evento")[0].strip()
            cache[url] = text[:1500]
        except Exception as e:
            log.warning("descricao %s falhou: %s", url, e)
            return ""
    return cache[url]


def sympla(start, end):
    found = {}
    for q in SYMPLA_TERMS + [b[0] for b in BIG_EVENTS]:
        body = {"service": "/v4/search", "params": {"only": "name,start_date,location,url", "q": q, "limit": "50",
                "page": 1, "sort": "date", "type": "normal", "need_pay": "1", "matrix_category": "state", "state": "SP"}}
        try:
            r = requests.post("https://www.sympla.com.br/api/v1/search", json=body, headers=UA, timeout=40)
            r.raise_for_status()
        except Exception as e:
            log.warning("sympla %r falhou: %s", q, e)
            continue
        for e in r.json().get("data", []):
            day = dt.date.fromisoformat(e["start_date"][:10])
            loc = e.get("location") or {}
            if start <= day <= end and norm(loc.get("city") or "") in REGIAO:
                key = (norm(e["name"])[:40], day)
                found.setdefault(key, {"name": " ".join(e["name"].split()), "date": day, "city": loc.get("city"),
                                       "place": loc.get("name") or "", "url": e["url"]})
    return list(found.values())


def ai_filter(events):
    """Quem decide e so a IA, em 2 etapas: triagem permissiva pelo nome e avaliacao com a descricao do evento."""
    triage_schema = {"type": "object", "properties": {"eventos": {"type": "array", "items": {"type": "object",
        "properties": {"id": {"type": "integer"}, "possivel": {"type": "boolean"}}, "required": ["id", "possivel"]}}},
        "required": ["eventos"]}
    maybe = []
    for i in range(0, len(events), 15):
        batch = events[i:i + 15]
        lista = "\n".join(f"id {n}: {e['name']}" for n, e in enumerate(batch))
        ok = {x["id"] for x in llm_json(TRIAGEM, lista, triage_schema)["eventos"] if x["possivel"]}
        maybe += [e for n, e in enumerate(batch) if n in ok]
    log.info("triagem: %d de %d eventos seguem para avaliacao", len(maybe), len(events))

    eval_schema = {"type": "object", "properties": {
        "foco_principal": {"type": "string"}, "formato": {"type": "string"},
        "e_festa_balada_ou_show": {"type": "boolean"}, "nota": {"type": "integer"},
        "certeza": {"type": "string", "enum": ["alta", "baixa"]}},
        "required": ["foco_principal", "formato", "e_festa_balada_ou_show", "nota", "certeza"]}
    agent_schema = {k: v for k, v in eval_schema.items()}
    agent_schema["properties"] = {k: v for k, v in eval_schema["properties"].items() if k != "certeza"}
    agent_schema["required"] = [k for k in eval_schema["required"] if k != "certeza"]
    cache = json.load(open(DESC_CACHE)) if os.path.exists(DESC_CACHE) else {}
    evals = json.load(open(EVAL_CACHE)) if os.path.exists(EVAL_CACHE) else {}
    keep = []
    for e in maybe:
        r = evals.get(e["url"])  # o mesmo evento aparece varias semanas: avalia uma vez so
        if r is None:
            desc = _description(e["url"], cache)
            info = (f"Nome: {e['name']}\nData: {e['date']:%d/%m/%Y}\nLocal: {e['place']} — {e['city']}\n"
                    f"Link do ingresso: {e['url']}\nDescrição: {desc or '(vazia)'}")
            try:
                r = llm_json(AVALIACAO, info, eval_schema)
                if r.get("certeza") == "baixa" or not desc:
                    log.info("duvida sobre %r: modo agente", e["name"])
                    r = {**agent.investigate(AGENTE, info, agent_schema, label=e["name"][:30]), "certeza": "pesquisada"}
            except Exception:
                log.exception("avaliacao falhou: %s", e["name"])
                continue
            evals[e["url"]] = r
        log.info("nota %2s festa=%s | %s | %s", r["nota"], r["e_festa_balada_ou_show"], e["name"], r["foco_principal"])
        if r["nota"] >= MIN_NOTA and not r["e_festa_balada_ou_show"]:
            keep.append({**e, "nota": r["nota"], "foco": r["foco_principal"]})
    os.makedirs(DATA_DIR, exist_ok=True)
    json.dump(cache, open(DESC_CACHE, "w"), ensure_ascii=False)
    json.dump(evals, open(EVAL_CACHE, "w"), ensure_ascii=False)
    return keep


# ---------- grandes eventos ----------
def _snippets(term, year):
    """Trechos de resultados de busca. Eles costumam trazer a data escrita por extenso.
    Usa o SearXNG do homelab; o DuckDuckGo direto fica de reserva."""
    try:
        found = [f"{x['titulo']} — {x['trecho']}" for x in agent.search(f"{term} {year} data local", n=10)]
        if found:
            return found
    except Exception as e:
        log.warning("searxng falhou: %s", e)
    for attempt in range(2):
        time.sleep(6 + attempt * 25)  # o DDG bloqueia buscas em sequencia rapida (responde 202 vazio)
        r = requests.post("https://html.duckduckgo.com/html/", data={"q": f"{term} {year} data local", "kl": "br-pt"},
                          headers=UA, timeout=30)
        found = [" ".join(re.sub(r"<[^>]+>", "", html.unescape(s)).split())
                 for s in re.findall(r'class="result__snippet"[^>]*>(.*?)</a>', r.text, re.S)]
        if found:
            return found[:10]
    return []


def _headlines(term):
    q = urllib.parse.quote(f'"{term}" when:365d')
    xml = http_get(f"https://news.google.com/rss/search?q={q}&hl=pt-BR&gl=BR&ceid=BR:pt-419").text
    titles = [html.unescape(t) for t in re.findall(r"<item><title>(.*?)</title>", xml)]
    return titles[:25]


def _confirmed(day, headlines):
    """A data so vale se aparecer escrita em alguma manchete (evita data inventada pela IA)."""
    mes = MESES[day.month - 1]
    pats = [rf"\b0?{day.day}\b[^.]{{0,25}}{mes}", rf"\b0?{day.day}/0?{day.month}\b"]
    return any(re.search(p, h, re.I) for h in headlines for p in pats)


CACHE_FILE = os.path.join(DATA_DIR, "big_events.json")


def _load():
    return json.load(open(CACHE_FILE)) if os.path.exists(CACHE_FILE) else {}


def _save(cache):
    os.makedirs(DATA_DIR, exist_ok=True)
    json.dump(cache, open(CACHE_FILE, "w"), ensure_ascii=False, indent=1)


def refresh_big_events(today, n=SEARCHES_PER_RUN):
    """Rotina diaria: procura a proxima edicao de ate `n` eventos da lista que estao sem data futura.
    Devolve os eventos que ganharam data nova (para avisar o dono)."""
    cache = _load()
    schema = {"type": "object", "properties": {"data_inicio": {"type": "string"}, "data_fim": {"type": "string"},
              "cidade": {"type": "string"}}, "required": ["data_inicio", "data_fim", "cidade"]}
    system = (f"Hoje é {today:%Y-%m-%d}. Com base SOMENTE nos textos, diga a data da PRÓXIMA edição (que ainda não "
              "terminou) do evento citado. Formato YYYY-MM-DD. Se os textos não trazem a data dessa próxima edição, "
              "use string vazia. Não chute.")
    checked = cache.setdefault("_checked", {})
    pending = [(t, l) for t, l in BIG_EVENTS
               if not (cache.get(t) and dt.date.fromisoformat(cache[t]["end"]) >= today)]  # sem data futura conhecida
    pending.sort(key=lambda tl: checked.get(tl[0], ""))  # os verificados ha mais tempo primeiro
    found = []
    for term, label in pending[:n]:
        checked[term] = today.isoformat()
        try:
            heads = _snippets(term, today.year if today.month < 11 else today.year + 1) + _headlines(term)
            ans = llm_json(system, f"Evento: {term}\nTextos:\n" + "\n".join(f"- {h}" for h in heads), schema)
            start = dt.date.fromisoformat(ans["data_inicio"]) if ans["data_inicio"] else None
            end = dt.date.fromisoformat(ans["data_fim"]) if ans["data_fim"] else start
            if start and end and end >= today and _confirmed(start, heads):
                cache[term] = {"label": label, "start": start.isoformat(), "end": end.isoformat(),
                               "city": ans["cidade"], "url": None}
                try:
                    cache[term]["url"] = official_link(term, label)
                except Exception as e:
                    log.warning("link oficial %s falhou: %s", term, e)
                found.append({**cache[term], "start": start, "end": end})
            log.info("grande evento %s -> %s", term, cache.get(term))
        except Exception as e:
            log.warning("grande evento %s falhou: %s", term, e)
        _save(cache)
    return found


def official_link(term, label):
    """Site oficial (ou pagina oficial de ingressos) de um grande evento, escolhido pela IA e conferido."""
    results = agent.search(f"{term} site oficial", n=8)
    if not results:
        return None
    lista = "\n".join(f"{i}: {r['titulo']} — {r['link']} — {r['trecho'][:150]}" for i, r in enumerate(results))
    schema = {"type": "object", "properties": {"indice": {"type": "integer"}}, "required": ["indice"]}
    system = (f"Qual destes resultados é o SITE OFICIAL do evento '{label}' (ou a página oficial de ingressos)? "
              "Não escolha notícias, blogs, agregadores de eventos nem revendas. Se nenhum for oficial, devolva -1.")
    i = llm_json(system, lista, schema)["indice"]
    if not 0 <= i < len(results):
        return None
    url = results[i]["link"]
    key = norm(term).split()[0]  # confere: o nome do evento precisa aparecer na pagina
    try:
        if key in norm(agent.read_page(url, limit=20000)):
            return url
    except Exception as e:
        log.warning("link oficial %s nao abriu: %s", url, e)
    return None


def fill_links(n=3):
    """Completa o link oficial dos grandes eventos cadastrados que ainda nao tem."""
    cache = _load()
    labels = dict(BIG_EVENTS)
    for term in [k for k, v in cache.items() if not k.startswith("_") and not v.get("url")][:n]:
        try:
            cache[term]["url"] = official_link(term, labels.get(term, term))
            log.info("link oficial %s -> %s", term, cache[term]["url"])
        except Exception as e:
            log.warning("link oficial %s falhou: %s", term, e)
        _save(cache)


def big_events(today, horizon_days=75):
    """Grandes eventos com data conhecida que ainda nao terminaram (so le o cadastro, nao pesquisa)."""
    out = []
    for k, v in _load().items():
        if k.startswith("_"):
            continue
        start, end = dt.date.fromisoformat(v["start"]), dt.date.fromisoformat(v["end"])
        if end >= today and start <= today + dt.timedelta(days=horizon_days):
            out.append({**v, "start": start, "end": end, "big": True})
    return sorted(out, key=lambda v: v["start"])


def top_events(picked, big, today, n=5):
    """Top N: grandes eventos das proximas 2 semanas primeiro; o resto a IA escolhe por relevancia para o grupo."""
    soon = [b for b in big if b["start"] <= today + dt.timedelta(days=14)]
    as_event = lambda b: {"name": b["label"], "date": b["start"], "end": b["end"], "city": b["city"],
                          "url": b.get("url"), "big": True}
    rest = [as_event(b) for b in big if b not in soon] + picked
    top = [as_event(b) for b in soon][:n]
    if len(top) < n and rest:
        lista = "\n".join(f"id {i}: {e['name']} — {e['date']:%d/%m} — {e['city']}"
                          + (" — GRANDE EVENTO ANUAL" if e.get("big") else f" — nota {e.get('nota')} — {e.get('foco', '')}")
                          for i, e in enumerate(rest))
        schema = {"type": "object", "properties": {"ids": {"type": "array", "items": {"type": "integer"}}},
                  "required": ["ids"]}
        system = (f"Escolha os {n - len(top)} eventos mais interessantes para um grupo de amigos gamers que moram em "
                  "Campinas, Jundiaí, Sorocaba, Itu, Salto e Grande São Paulo. Priorize: eventos grandes ou "
                  "conhecidos, foco em videogames/retrogames, depois anime/cosplay/cultura pop, eventos mais próximos "
                  "dessas cidades e datas mais próximas. Devolva os ids em ordem de importância.")
        try:
            ids = llm_json(system, lista, schema)["ids"]
        except Exception:
            log.exception("ranking de eventos falhou")
            ids = list(range(len(rest)))
        seen = set()
        for i in ids:
            if 0 <= i < len(rest) and i not in seen and len(top) < n:
                seen.add(i)
                top.append(rest[i])
        # se a IA devolveu menos do que o pedido, completa pelos de maior nota (grandes eventos contam como 10)
        for i in sorted(set(range(len(rest))) - seen, key=lambda i: (-(10 if rest[i].get("big") else rest[i].get("nota", 0)),
                                                                     rest[i]["date"])):
            if len(top) >= n:
                break
            top.append(rest[i])
    return sorted(top, key=lambda e: e["date"])
