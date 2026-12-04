"""Nerdola Game News: edicao semanal no grupo de games.

Uso:
  python -m app.main            # agenda os envios e fica rodando
  python -m app.main preview    # so imprime a edicao
  python -m app.main send owner # envia agora para o privado do dono (teste)
  python -m app.main send group # envia agora para o grupo
  python -m app.main refresh    # procura datas novas dos grandes eventos agora
  python -m app.main watch      # roda a checagem de precos dos monitorados (envia avisos ao grupo)
  python -m app.main cmd "/monitorar sotf"  # simula um comando e imprime a resposta (sem enviar)
"""
import logging
import os
import sys
import time

import requests
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from . import edition, events, links, watch, webhook
from .common import TZ, edition_day, fmt_day, today

log = logging.getLogger("nerdola-games")

WAHA_BASE_URL = os.environ.get("WAHA_BASE_URL", "http://host.docker.internal:3002").rstrip("/")
WAHA_API_KEY = os.environ.get("WAHA_API_KEY", "")
WAHA_SESSION = os.environ.get("WAHA_SESSION", "default")
TARGETS = {"group": os.environ.get("GROUP_CHAT_ID", ""), "owner": os.environ.get("OWNER_CHAT_ID", "")}
# Padrao: segunda 7h30. Monta e envia assim que ficar pronta.
SEND_CRON = os.environ.get("SEND_CRON", "30 7 * * mon")
PREPARE_CRON = os.environ.get("PREPARE_CRON", "")  # opcional: montar antes e enviar no SEND_CRON
REFRESH_CRON = os.environ.get("REFRESH_CRON", "0 10 * * *")
# Para onde vai o envio agendado: "owner" (so o dono, fase de testes) ou "group" (o grupo)
SEND_TARGET = os.environ.get("SEND_TARGET", "owner")
WATCH_CRON = os.environ.get("WATCH_CRON", "0 12 * * *")


def send_text(chat_id, text):
    r = requests.post(f"{WAHA_BASE_URL}/api/sendText", headers={"X-Api-Key": WAHA_API_KEY}, timeout=60,
                      json={"session": WAHA_SESSION, "chatId": chat_id, "text": text})
    r.raise_for_status()


_prepared = {}  # edicao montada com antecedencia (a IA leva varios minutos avaliando eventos)


def prepare(target):
    if target != "group":
        links.SHORT_PREFIX = "gt"  # testes nao ocupam os links curtos da edicao real
    _prepared[(target, edition_day())] = edition.build(edition_day())
    log.info("edicao preparada para %s", target)


def send(target):
    if (target, edition_day()) not in _prepared:
        prepare(target)
    msgs = _prepared.pop((target, edition_day()))
    for text in msgs:
        send_text(TARGETS[target], text)
        time.sleep(2)
    log.info("edicao enviada para %s (%d mensagens)", target, len(msgs))


def refresh():
    """Rotina diaria: busca datas novas dos grandes eventos (e links oficiais que faltam) e avisa o dono."""
    events.fill_links()
    for e in events.refresh_big_events(today()):
        when = fmt_day(e["start"]) if e["start"] == e["end"] else f"{e['start']:%d/%m} a {e['end']:%d/%m/%Y}"
        send_text(TARGETS["owner"], f"📅 *Nerdola Games:* encontrei data nova!\n*{e['label']}* — {when}"
                                    f"{(' · ' + e['city']) if e['city'] else ''}\n_Se estiver errada, avise o Claude._")


def check_prices():
    """Checagem diaria dos monitorados: so manda mensagem ao grupo se houver aviso."""
    for text in watch.daily_check():
        send_text(TARGETS["group"], text)
        time.sleep(2)


def main():
    cmd = sys.argv[1:] or ["serve"]
    if cmd[0] == "preview":
        print("\n\n=========\n\n".join(edition.build(edition_day())))
    elif cmd[0] == "send":
        send(cmd[1] if len(cmd) > 1 else "owner")
    elif cmd[0] == "refresh":
        refresh()
    elif cmd[0] == "watch":
        check_prices()
    elif cmd[0] == "cmd":
        print(watch.handle(" ".join(cmd[1:]), "teste@cli", "teste"))
    else:
        links.serve(8000)
        webhook.serve(8001, send_text)
        sched = BlockingScheduler(timezone=TZ)
        if PREPARE_CRON:
            sched.add_job(prepare, CronTrigger.from_crontab(PREPARE_CRON, timezone=TZ), args=[SEND_TARGET],
                          misfire_grace_time=3600)
        sched.add_job(send, CronTrigger.from_crontab(SEND_CRON, timezone=TZ), args=[SEND_TARGET],
                      misfire_grace_time=3 * 3600)
        sched.add_job(refresh, CronTrigger.from_crontab(REFRESH_CRON, timezone=TZ), misfire_grace_time=6 * 3600)
        sched.add_job(check_prices, CronTrigger.from_crontab(WATCH_CRON, timezone=TZ), misfire_grace_time=6 * 3600)
        log.info("agendado: edicao %r -> %s | grandes eventos %r | precos %r", SEND_CRON, SEND_TARGET,
                 REFRESH_CRON, WATCH_CRON)
        sched.start()


if __name__ == "__main__":
    main()
