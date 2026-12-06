#!/usr/bin/env python3
"""Daily Drop - run `python3 server.py` then open http://127.0.0.1:8766/edit.html"""
import json
import mimetypes
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

import engine

WEB = Path(__file__).resolve().parent / "web"
PORT = int(os.environ.get("DAILY_DROP_PORT", 8766))
PAGES = {"", "today", "find", "edit", "calendar", "shorts", "library", "covers", "stats", "rules", "settings"}


def api(method, path, body):
    st = engine.state()
    proj = lambda: st["projects"][body.get("project") or st["current"]]
    if path == "state":
        return {**st, "stats": engine.stats()}
    if method != "POST":
        raise ValueError("Unknown request")
    if path == "find":
        return engine.find_footage(body["source"], body.get("keyword", ""), body.get("from", ""), body.get("to", ""))
    if path == "import":
        if not body.get("paths"):
            raise ValueError("Pick at least one clip")
        p = engine.create_project(body.get("title") or "Untitled video", body["paths"])
        p["steps"] = [s.strip() for s in body.get("steps", []) if s.strip()]
        engine.start_edit(p["id"])
        return p
    if path == "open":
        st["current"] = body["project"]
    elif path == "edit":
        engine.start_edit(proj()["id"], final=bool(body.get("final")))
    elif path == "piece":                       # take a piece out / put it back
        p = proj()
        p["pieces"][body["id"]]["keep"] = bool(body["keep"])
        engine._layout(p)
    elif path == "note":
        proj()["notes"].append({"text": body["text"].strip(), "done": False})
    elif path == "note_done":
        proj()["notes"][body["i"]]["done"] = bool(body["done"])
    elif path == "steps":
        p = proj()
        p["steps"] = [s.strip() for s in body["steps"] if s.strip()]
        engine._assign_steps(p)
        engine._layout(p)
    elif path == "products":
        p = proj()
        p["products"] = [s.strip() for s in body["products"] if s.strip()]
        p["caption"] = engine.build_caption(p)
    elif path == "caption":
        proj()["caption"] = body["caption"]
    elif path == "calendar":
        item = next(c for c in st["calendar"] if c["id"] == body["id"])
        item.update({k: body[k] for k in ("when", "status") if k in body})
    elif path == "rules":
        for k, v in body["rules"].items():
            if k in engine.DEFAULT_RULES:
                st["rules"][k] = v
    elif path == "settings":
        for k in ("library", "music_path", "post_hour"):
            if k in body:
                st["settings"][k] = body[k]
        st["settings"]["library"] = str(Path(st["settings"]["library"]).expanduser().resolve())
    else:
        raise ValueError("Unknown request")
    engine.save()
    return {"ok": True}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _file(self, path):
        if not path.is_file():
            return self.send_error(404)
        size = path.stat().st_size
        start, end = 0, size - 1
        m = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if m and (m.group(1) or m.group(2)):          # the video player seeks with Range requests
            if m.group(1):
                start, end = int(m.group(1)), int(m.group(2) or end)
            else:
                start = max(0, size - int(m.group(2)))
            end = min(end, size - 1)
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            with open(path, "rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = f.read(min(1 << 16, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _handle(self, method):
        path = unquote(urlparse(self.path).path).lstrip("/")
        if path.startswith("api/"):
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}") if n else {}
                return self._json(api(method, path[4:], body))
            except Exception as e:
                return self._json({"error": str(e) or type(e).__name__}, 400)
        if path.startswith("media/"):                 # anything inside the library folder, nothing outside it
            lib = engine.library().resolve()
            f = (lib / path[6:]).resolve()
            return self._file(f) if lib in f.parents else self.send_error(403)
        if path.removesuffix(".html") in PAGES:
            return self._file(WEB / "index.html")
        f = (WEB / path).resolve()
        return self._file(f) if WEB in f.parents else self.send_error(403)

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")


if __name__ == "__main__":
    import shutil
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        sys.exit("Daily Drop needs ffmpeg. Mac: brew install ffmpeg   Windows: winget install ffmpeg")
    engine.state()
    print(f"Daily Drop is running:  http://127.0.0.1:{PORT}/edit.html   (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
