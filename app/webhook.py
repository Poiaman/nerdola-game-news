"""Recebe mensagens do WAHA (porta propria, fora do caminho publico das paginas) e responde os comandos."""
import collections
import json
import logging
import os
import queue
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import watch

log = logging.getLogger(__name__)

TOKEN = os.environ.get("WEBHOOK_TOKEN", "")
# Onde os comandos valem: o grupo e o privado do dono (para testes)
ALLOWED_CHATS = {c for c in (os.environ.get("GROUP_CHAT_ID", ""), os.environ.get("OWNER_CHAT_ID", "")) if c}

_jobs = queue.Queue()
_seen = collections.deque(maxlen=500)


def _parse(payload):
    body = payload.get("payload") or {}
    data = body.get("_data") or {}
    info = data.get("Info") or {}
    msg = data.get("Message") or {}
    text = (body.get("body") or msg.get("conversation") or (msg.get("extendedTextMessage") or {}).get("text") or "")
    return {
        "id": body.get("id") or info.get("ID") or "",
        "chat": body.get("from") or info.get("Chat") or "",
        "sender": info.get("SenderAlt") or info.get("Sender") or body.get("participant") or body.get("from") or "",
        "name": info.get("PushName") or body.get("pushName") or "",
        "from_me": bool(body.get("fromMe") or info.get("IsFromMe")),
        "text": text.strip(),
    }


def _worker(send_text):
    while True:
        m = _jobs.get()
        try:
            answer = watch.handle(m["text"], m["sender"], m["name"] or m["sender"].split("@")[0])
            if answer:
                send_text(m["chat"], answer)
        except Exception:
            log.exception("falha no comando %r", m["text"])
            try:
                send_text(m["chat"], "❌ Deu um erro aqui do meu lado. Tenta de novo daqui a pouco?")
            except Exception:
                log.exception("falha avisando erro")


def serve(port, send_text):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            ok = TOKEN and self.path == f"/webhook/waha/{TOKEN}"
            self.send_response(200 if ok else 404)
            self.end_headers()
            if not ok:
                return
            try:
                payload = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            except Exception:
                return
            if payload.get("event") != "message":
                return
            m = _parse(payload)
            if m["from_me"] or m["chat"] not in ALLOWED_CHATS or not m["text"] or m["id"] in _seen:
                return
            if not (m["text"].startswith("/") or m["text"].strip().isdigit()):
                return
            _seen.append(m["id"])
            _jobs.put(m)

    threading.Thread(target=_worker, args=(send_text,), daemon=True).start()
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log.info("webhook em :%d", port)
