"""One local server per batch. No directory listing or arbitrary file endpoints."""
import contextlib
import fcntl
import json
import mimetypes
import os
import re
import secrets
import shlex
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from app_intake import Intake
from app_review import Listening, guarded
from archive_batch import archive_batch
from batch_copies import local_copies, scan_copies
from flatten import flatten
from library import ROOT, write_json
from migration import migrate
from prepare import require
from originals import move_originals, remaining
from processed import (ARCHIVE, LAUNCHER, ORIGINAL, PICKS, REVIEW, WORK_FILE, archive_folder,
                       is_review_folder, metadata_folder, original_folder, review_folder)


def install(folder):
    guarded(folder)
    require(folder.is_dir(), "Choose an existing review folder.")
    launcher = metadata_folder(folder) / LAUNCHER
    body = ('#!/bin/sh\n# Swing Music batch launcher\n'
            'export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"\n'
            'exec ' + shlex.quote(str(ROOT / "swing")) + ' open "$(dirname "$0")"\n')
    if launcher.exists() or launcher.is_symlink():
        require(launcher.is_file() and not launcher.is_symlink() and launcher.read_text() == body,
                f"Existing launcher differs. Check {launcher}.")
    else:
        with launcher.open("x") as stream:
            stream.write(body)
    launcher.chmod(0o700)
    return launcher


class Batch:
    def __init__(self, folder):
        folder = folder.expanduser().resolve()
        require(folder.name and folder.is_dir(), "Choose an existing music folder.")
        # The original can be rediscovered while resuming a managed review folder.
        # Preserve which of the two the user actually opened.
        self.selected = folder
        require(folder.name not in {ARCHIVE, ORIGINAL}, "Open the batch folder or _TO_REVIEW to continue.")
        self.collected = folder.name == PICKS or (not is_review_folder(folder) and (folder / PICKS).is_dir())
        if self.collected:
            self.root = folder if folder.name == PICKS else folder / PICKS
            require(not (self.root.parent / REVIEW).exists(), "Check both _TO_REVIEW and _TO_LIBRARY before continuing.")
            self.source = None
        else:
            self.source = None if is_review_folder(folder) else folder
            self.root = folder if self.source is None else review_folder(folder)
        if self.source and self.root.exists():
            record = self.root / WORK_FILE
            require(record.is_file() and not record.is_symlink(),
                    f"Existing review folder is unmanaged. Check {self.root} before preparing copies.")
        self.review = Listening(self.root)
        self.intake = None if self.collected else Intake(self.source,self.root)
        # Legacy sibling review folders still open directly.
        original = original_folder(self.root) if self.intake else None
        if self.intake and self.source is None and self.intake.done and original.is_dir() and original.resolve() == original:
            self.source = self.intake.source = original
        self.local = self.source is not None and self.root == review_folder(self.source)
        if self.local:
            self.years = self.intake.file.with_name(self.intake.file.name.replace("intake-", "years-"))
        self.pending = {}
        self.lock = threading.Lock()
        # Both stages use the same lock, including sessions opened from the launcher.
        lock_root = self.root.parent / REVIEW if self.collected else self.root
        self.lockfile = self.review.cache.with_name(f"session-{Listening.session_id(lock_root)}.lock")

    @contextlib.contextmanager
    def exclusive(self):
        with self.lock, self.lockfile.open("a") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            if self.root.name == REVIEW and not self.root.exists() and (self.root.parent / PICKS).is_dir():
                self.collected = True
                self.local = False
                self.source = self.intake = None
                self.root = self.root.parent / PICKS
                self.review = Listening(self.root)
                self.pending.clear()
            guarded(self.root)
            yield

    def overview(self, force=False):
        summary = {}
        if self.root.is_dir():
            self.review.refresh(force)
            summary = self.review.summary()
        originals = {}
        if self.local:
            record = self.root / WORK_FILE
            archived = record.is_file() and json.loads(record.read_text()).get("local_archive")
            originals = {"folder":str(self.source / ORIGINAL), "stored":(self.source / ORIGINAL).is_dir(),
                         "available":bool(archived and not summary.get("pending") and remaining(self.source))}
        return dict(summary, collected=self.collected, workflow=6, originals=originals, local_archive=str(archive_folder(self.source)) if self.local else "",
                    selected=str(self.selected), source=str(self.source or ""), root=str(self.root),
                    launcher=(metadata_folder(self.root) / LAUNCHER).is_file())

    def action(self, name, data):
        if name == "overview":
            return self.overview(data.get("refresh",False))
        if self.collected:
            require(name in {"preview", "approve", "resume"}, "Picks collected. Open the Main library step.")
        if name == "intake":
            scan = self.intake.scan(self.review.audio_url)
            if self.local:
                scan["copies"] = scan_copies(self.source, self.years)
            return scan
        if name == "resume":
            return self.review.position()
        if name == "position":
            require(len(json.dumps(data))<16384, "Invalid bookmark.")
            write_json(self.review.bookmark, data)
            return {}
        if name == "edit":
            return self.review.edit(data)
        if name == "purge":
            return self.review.purge(data)
        if name == "preview":
            kind = data["kind"]
            require(not self.collected or kind == "migrate", "Picks collected. Preview the library copy.")
            arg = self.intake.plan(data) if kind=="prepare" else data.get("routes",[])
            if kind == "copies":
                arg = data.get("years", {})
                require(isinstance(arg, dict) and all(isinstance(s, str) for s in arg.values()),
                        "Check recording years.")
            result = self.run(kind,arg)
            self.pending.clear()
            if result.get("token"):
                key = secrets.token_urlsafe(24)
                self.pending[key] = (kind,arg,result.pop("token"))
                result["approval"] = key
            return result
        if name == "approve":
            action = self.pending.pop(data["approval"],None)
            require(action, "This preview expired. Check the new plan first.")
            result = self.run(*action)
            if action[0] in ("archive", "migrate"):
                path = self.review.history
                history = json.loads(path.read_text()) if path.is_file() and not path.is_symlink() else {}
                history[action[0]] = {"when":datetime.now().strftime("%d %b %Y · %H:%M"),
                                      "copied":result["copied"], "folder":result.get("library") or result["destination"]}
                write_json(path,history)
            return result
        raise ValueError("Unknown action.")

    def run(self, kind, arg, token=None):
        if kind == "prepare":
            result = self.intake.run(arg,token)
            if token:
                if not (self.root / LAUNCHER).exists():
                    install(self.root)
                if arg["action"] == "tag":
                    self.review.refresh(True)
            return result
        if kind == "copies":
            require(self.local, "Open the original batch to prepare local copies.")
            result = local_copies(self.source, arg, token)
            if token:
                if not (self.root / LAUNCHER).exists():
                    install(self.root)
                self.review.refresh(True)
            return result
        if kind == "originals":
            require(self.local, "Open the batch folder to put away originals.")
            return move_originals(self.source, token)
        if kind == "archive":
            return archive_batch(self.root,token)
        if kind == "flatten":
            return flatten(self.root,token)
        if kind == "migrate":
            require(self.root.name != REVIEW, "Collect the picks into _TO_LIBRARY first.")
            return migrate(self.root,arg,token)
        raise ValueError("Unknown batch action.")


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass  # Keep the private session URL out of access logs.

    def send(self, status, content, mime="application/json"):
        self.send_response(status)
        self.send_header("Cache-Control","no-store")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; "
                         "script-src 'unsafe-inline'; media-src 'self'; connect-src 'self'; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(content)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(content)

    def route(self):
        if self.headers.get("Host")!=self.server.host or not self.path.startswith(self.server.prefix):
            self.send_error(404)
            return None
        self.server.active = time.monotonic()
        return self.path[len(self.server.prefix):]

    def do_POST(self):
        name = self.route()
        if name is None:
            return
        if self.headers.get("Origin") != self.server.origin or self.headers.get_content_type()!="application/json":
            return self.send_error(403)
        try:
            size = int(self.headers["Content-Length"])
            require(0 < size <= 4_000_000, "Invalid request size.")
            data = json.loads(self.rfile.read(size))
            require(isinstance(data,dict), "Invalid request.")
            with self.server.batch.exclusive():
                result = self.server.batch.action(name,data)
            content = json.dumps(result).encode()
        except Exception as error:
            return self.send(409,json.dumps({"error":str(error)}).encode())
        self.send(200,content)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        name = self.route()
        if name is None:
            return
        batch = self.server.batch
        try:
            if not name:
                return self.send(200,(ROOT/"app.html").read_bytes(),"text/html; charset=utf-8")
            if name=="listen":
                with batch.exclusive():
                    page = batch.review.html()
                return self.send(200,page.encode(),"text/html; charset=utf-8")
            if name.startswith("audio/") and (file:=batch.review.media.get(name[6:])):
                if file.is_file() and file.resolve()==file:
                    return self.audio(file)
        except (ConnectionError,BrokenPipeError):
            return
        except Exception as error:
            return self.send(409,str(error).encode(),"text/plain; charset=utf-8")
        self.send_error(404)

    def audio(self,file):
        with file.open("rb") as stream:
            size = os.fstat(stream.fileno()).st_size
            start, end = 0, size-1
            header = self.headers.get("Range")
            if header:
                match = re.fullmatch(r"bytes=(\d+)-(\d*)",header)
                if not match or int(match[1])>min(end,int(match[2] or end)):
                    return self.send_error(416)
                start,end = int(match[1]),min(end,int(match[2] or end))
            self.send_response(206 if header else 200)
            if header:
                self.send_header("Content-Range",f"bytes {start}-{end}/{size}")
            self.send_header("Accept-Ranges","bytes")
            self.send_header("Content-Type",mimetypes.guess_type(file.name)[0] or "application/octet-stream")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Cache-Control","no-store")
            remaining = end+1-start
            self.send_header("Content-Length",str(remaining))
            self.end_headers()
            if self.command == "HEAD":
                return
            stream.seek(start)
            while remaining and (block:=stream.read(min(remaining,128*1024))):
                self.wfile.write(block)
                remaining -= len(block)


def server_for(folder):
    batch = Batch(folder)
    server = ThreadingHTTPServer(("127.0.0.1",0),Handler)
    server.batch = batch
    server.host = f"127.0.0.1:{server.server_port}"
    server.origin = "http://" + server.host
    server.prefix = "/" + secrets.token_urlsafe(32) + "/"
    server.url = server.origin + server.prefix
    server.active = time.monotonic()
    server.timeout = 5
    return server


FOLDER_PICKER = """
try
    set selectedFolder to choose folder with prompt "Swing Music — Choose a new music folder or an existing review folder"
    return POSIX path of selectedFolder
on error number -128
    return ""
end try
"""


def choose_folder():
    require(sys.platform == "darwin", "Pass a folder path to ./swing open on this platform.")
    result = subprocess.run(["/usr/bin/osascript", "-e", FOLDER_PICKER], capture_output=True, text=True)
    require(result.returncode == 0, result.stderr.strip() or "Could not open the folder picker.")
    selected = result.stdout.removesuffix("\n")
    return Path(selected) if selected else None


def launch(folder,no_browser=False,install_only=False):
    if folder is None:
        require(not install_only, "Pass the existing review folder to --install-only.")
        folder = choose_folder()
        if folder is None:
            return
    if install_only:
        print(install(folder.expanduser().resolve()))
        return
    with server_for(folder) as server:
        print(f"Swing Music · {server.url}\nLeave this window open. Press Ctrl-C to quit.",flush=True)
        if not no_browser:
            webbrowser.open(server.url)
        try:
            while time.monotonic()-server.active < 3600 or server.batch.lock.locked():
                server.handle_request()
        except KeyboardInterrupt:
            pass
