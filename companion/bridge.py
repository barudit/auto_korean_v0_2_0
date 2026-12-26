"""Local-only asynchronous bridge for the DST Auto Korean development mod."""
from __future__ import annotations

from runtime_paths import configure, STORE
configure()

import argparse
import json
import os
import queue
import re
import sqlite3
import threading
from translation_memory import Memory
from console_stop import ConsoleStop
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable

HERE = Path(__file__).resolve().parent
PORT = 18746
MAX_BODY = 64 * 1024
MAX_TEXT_BYTES = 768
MAX_BATCH = 16
MAX_QUEUE = 512
HANGUL = re.compile(r"[\u1100-\u11ff\u3130-\u318f\uac00-\ud7a3]")
KANA = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff]")
HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
LATIN = re.compile(r"[A-Za-z]")
CYRILLIC = re.compile(r"[\u0400-\u052f]")
TECHNICAL = re.compile(r"[%{}<>\\/\x00-\x08\x0b-\x1f\x7f]|^\s*[\d\W_]+$|^[\w-]+_[\w-]+$|^[\w-]+\.[\w]+$")


def source_language(text: str) -> str | None:
    """Conservative language detection; Han-only Japanese is ambiguous."""
    if not isinstance(text, str) or not 2 <= len(text.encode("utf-8")) <= MAX_TEXT_BYTES:
        return None
    if HANGUL.search(text) or TECHNICAL.search(text):
        return None
    if KANA.search(text):
        return "ja"
    if HAN.search(text):
        return "zh"
    if CYRILLIC.search(text):
        return None
    return "en" if LATIN.search(text) else None


def valid_translation(text: str) -> bool:
    return isinstance(text, str) and bool(HANGUL.search(text)) and len(text.encode("utf-8")) <= MAX_TEXT_BYTES * 4 and not re.search(r"[\x00-\x08\x0b-\x1f\x7f]", text)


def read_glossary(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict) or not all(isinstance(k, str) and isinstance(v, str) and valid_translation(v) for k, v in value.items()):
        raise ValueError("glossary.json must contain source-text: Korean-text pairs")
    return value


class ArgosBackend:
    def __init__(self):
        os.environ.setdefault("ARGOS_DEVICE_TYPE", "cpu")
        os.environ.setdefault("OMP_NUM_THREADS", "2")
        from argostranslate import translate
        self.translate = translate
        languages = translate.get_installed_languages()
        self.languages = {language.code: language for language in languages}
        if "ko" not in self.languages or "en" not in self.languages:
            raise RuntimeError("English-to-Korean model missing. Run setup.bat in the main folder first.")
        self.available = []
        self.routes = {}
        for lang in ("en", "zh", "ja"):
            if lang in self.languages:
                try:
                    route = self.languages[lang].get_translation(self.languages["ko"])
                    if route is not None:
                        self.available.append(lang)
                        self.routes[lang] = route
                except Exception:
                    pass
        if "en" not in self.routes:
            raise RuntimeError("English-to-Korean route missing. Run setup.bat in the main folder first.")

    def __call__(self, lang: str, text: str) -> str | None:
        route = self.routes.get(lang)
        return route.translate(text).strip() if route is not None else None


class TranslationService:
    """Deduplicated bounded queue and SQLite cache; HTTP never waits on inference."""

    def __init__(self, backend: Callable[[str, str], str | None], db_path: Path, glossary: dict[str, str], namespace: str = "argos-v1"):
        self.memory = Memory(db_path.with_name(db_path.stem + "_reviewed.sqlite3"))
        self.contexts = {}
        self.backend = backend
        self.glossary = glossary
        self.namespace = namespace
        self.lock = threading.RLock()
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS translations (engine TEXT, lang TEXT, source TEXT, result TEXT, PRIMARY KEY(engine, lang, source))")
        self.db.commit()
        self.work: queue.Queue[tuple[str, str]] = queue.Queue(MAX_QUEUE)
        self.pending: set[tuple[str, str]] = set()
        self.skipped: set[tuple[str, str]] = set()
        self.stats = {"translated": 0, "cache_hits": 0, "skipped": 0, "errors": 0}
        self.worker = threading.Thread(target=self._worker, daemon=True, name="translate-worker")
        self.worker.start()

    def lookup(self, text: str, context: str = "legacy") -> dict:
        if HANGUL.search(text):
            return {"state": "skip"}
        reviewed = self.memory.get(context, text)
        if reviewed:
            return {"state": "ready", "text": reviewed["target"]} if reviewed["status"] == "approved" else {"state": "review"}
        lang = source_language(text)
        if lang is None:
            return {"state": "skip"}
        if text in self.glossary:
            return {"state": "ready", "text": self.glossary[text]}
        key = (lang, text)
        with self.lock:
            row = self.db.execute("SELECT result FROM translations WHERE engine=? AND lang=? AND source=?", (self.namespace, *key)).fetchone()
            if row and valid_translation(row[0]):
                self.stats["cache_hits"] += 1
                try:
                    self.memory.put(context, text, row[0], lang)
                    return {"state": "review"}
                except ValueError:
                    return {"state": "skip"}
            attempt = self.memory.cached_draft(lang,text)
            if attempt:
                if attempt['reason']: return {"state":"skip"}
                self.memory.put(context,text,attempt['result'],lang)
                return {"state":"review"}
            if key in self.skipped:
                return {"state": "skip"}
            self.contexts.setdefault(key, set()).add(context)
            if key not in self.pending:
                try:
                    self.work.put_nowait(key)
                    self.pending.add(key)
                except queue.Full:
                    pass
        return {"state": "pending"}

    def _worker(self):
        while True:
            key = self.work.get()
            if key is None:
                self.work.task_done()
                return
            lang, text = key
            try:
                result = self.backend(lang, text)
                self.memory.cache_draft(lang,text,result)
                with self.lock:
                    if isinstance(result, str) and valid_translation(result):
                        self.db.execute("INSERT OR REPLACE INTO translations VALUES(?,?,?,?)", (self.namespace, lang, text, result))
                        self.db.commit()
                        for context in self.contexts.pop((lang,text), set()):
                            try: self.memory.put(context, text, result, lang)
                            except ValueError: pass
                        self.stats["translated"] += 1
                    else:
                        self.skipped.add((lang, text))
                        self.stats["skipped"] += 1
            except Exception as exc:
                # Never write source text or user secrets into console logs.
                print(f"[translator] {type(exc).__name__}: translation failed; original kept.", flush=True)
                with self.lock:
                    self.skipped.add((lang, text))
                    self.stats["errors"] += 1
            finally:
                with self.lock:
                    self.pending.discard((lang, text))
                    self.contexts.pop((lang,text), None)
                    if len(self.skipped) > 24000:
                        self.skipped.clear()
                self.work.task_done()

    def close(self):
        self.work.join()
        self.work.put(None)
        self.worker.join(timeout=10)
        if self.worker.is_alive(): raise RuntimeError("Translation worker still active")
        self.db.close()
        self.memory.close()

    def health(self) -> dict:
        with self.lock:
            return {"status": "ok", "protocol": 2, "review_required": True, "queued": len(self.pending), **self.stats}


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, service):
        self.service = service
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    server: LocalServer

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, fmt, *args):
        pass  # avoid logging translation content/large amounts of requests.

    def _send(self, code: int, payload: dict):
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _local(self) -> bool:
        if self.client_address[0] != "127.0.0.1":
            return False
        # Refuse browser-origin requests and DNS-rebinding hosts. Game doesn't need CORS.
        if self.headers.get("Origin") or self.headers.get("Sec-Fetch-Site"):
            return False
        host = self.headers.get("Host", "").lower()
        return host in {"127.0.0.1", "localhost", f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}

    def do_GET(self):
        if not self._local():
            self._send(403, {"error": "local game requests only"})
        elif self.path == "/health":
            self._send(200, self.server.service.health())
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._local():
            return self._send(403, {"error": "local game requests only"})
        if self.path != "/v1/lookup":
            return self._send(404, {"error": "not found"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_BODY:
                return self._send(413, {"error": "invalid body size"})
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            items = body.get("items") if isinstance(body, dict) else None
            if items is None and isinstance(body,dict) and isinstance(body.get("texts"),list):
                items = [{"text":t,"context":"legacy"} for t in body["texts"]]
            if not isinstance(items,list) or not 1 <= len(items) <= MAX_BATCH:
                return self._send(400, {"error":"invalid items"})
            if any(not isinstance(i,dict) or not isinstance(i.get("text"),str) or not isinstance(i.get("context"),str)
                   or not 1 <= len(i["context"]) <= 2048 or len(i["text"].encode("utf-8")) > MAX_TEXT_BYTES for i in items):
                return self._send(400, {"error":"invalid item"})
        except (ValueError, UnicodeError, OSError):
            return self._send(400, {"error": "invalid JSON"})
        self._send(200, {"results": [self.server.service.lookup(i["text"], i["context"]) for i in items]})


DEMO = {"Crystal Lantern": "수정 등불", "A lamp for the cold night.": "추운 밤을 위한 등불.", "Moonlit Workshop": "달빛 작업장"}


def main():
    parser = argparse.ArgumentParser(description="DST automatic Korean translation companion")
    parser.add_argument("--demo", action="store_true", help="serve only the three synthetic test phrases without Argos")
    parser.add_argument("--check", action="store_true", help="verify installed English model with a synthetic phrase and exit")
    parser.add_argument("--check-all", action="store_true", help="verify English, Chinese and Japanese models and exit")
    options = parser.parse_args()
    if options.demo and (options.check or options.check_all):
        parser.error("--demo cannot be combined with model checks")
    try:
        if options.demo:
            backend = lambda lang, text: DEMO.get(text)
            namespace = "demo-v1"
            print("DEMO: only three synthetic test phrases are translated.")
        else:
            backend = ArgosBackend()
            namespace = "argos-v1"
            print("Available source languages:", ", ".join(backend.available))
        if options.check or options.check_all:
            cases = [("en", "A lamp for the cold night.")]
            if options.check_all:
                cases += [("zh", "这是一盏灯。"), ("ja", "これはランプです。")]
            for lang, sample in cases:
                text = backend(lang, sample)
                if not valid_translation(text):
                    raise RuntimeError(f"{lang} model produced no Korean output.")
                print(f"Model test result {lang}:", text)
            return
        data = STORE
        data.mkdir(exist_ok=True)
        glossary = read_glossary(HERE / "glossary.json")
        service = TranslationService(backend, data / "cache.sqlite3", glossary, namespace)
        with LocalServer(("127.0.0.1", PORT), service) as server:
            print(f"Auto Korean ready: http://127.0.0.1:{PORT}", flush=True)
            stopper = ConsoleStop(server)
            stopper.start()
            print("Keep this window open while playing. Ctrl+G to stop.", flush=True)
            try:
                server.serve_forever()
            finally:
                stopper.close()
                service.close()
    except KeyboardInterrupt:
        print("\nStopped.")
    except Exception as exc:
        print(f"Startup error: {exc}", flush=True)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
