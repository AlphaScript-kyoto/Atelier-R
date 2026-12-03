"""Atelier R スタジオ（app.py から分割。挙動変更なしのリファクタリング）。"""
from __future__ import annotations

import atexit
import base64
import ctypes
import hashlib
import hmac
import io
import json
import mimetypes
import os
import random
import re
import secrets
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import studio_core
from studio_core import APP_NAME, ROOT, STUDIO_HOST, STUDIO_PORT, agent_peer_ips, ensure_agent_token, port_is_open, refresh_tailscale_names, start_comfy_if_needed, stop_comfy_if_we_started
from studio_handler import StudioHandler, listen_for_progress


def studio_url() -> str:
    return f"http://{STUDIO_HOST}:{STUDIO_PORT}"


def open_studio_page() -> None:
    url = studio_url()
    if sys.platform == "win32":
        opened = subprocess.run(["cmd", "/c", "start", "", url], check=False)
        if opened.returncode == 0:
            print(f"ブラウザで開きました: {url}", flush=True)
            return
        print("ブラウザを自動で開けませんでした。", flush=True)
    if not webbrowser.open(url):
        print(f"自分でこのアドレスを開いてください: {url}", flush=True)


def notify_already_open() -> None:
    message = f"{APP_NAME} はすでに開いています。\nブラウザで開きました。\n{studio_url()}"
    print(message, flush=True)
    if sys.platform != "win32" or os.environ.get("STUDIO_SKIP_DIALOG") == "1":
        return
    ctypes.windll.user32.MessageBoxW(None, message, APP_NAME, 0x00050040)


def bind_studio_servers() -> list[ThreadingHTTPServer]:
    ThreadingHTTPServer.allow_reuse_address = True
    servers = [ThreadingHTTPServer((STUDIO_HOST, STUDIO_PORT), StudioHandler)]
    if not studio_core.TAILSCALE_IPV4:
        print("Tailscale のアドレスが見つかりません。このPCの中からだけ開けます。", flush=True)
        return servers
    try:
        servers.append(ThreadingHTTPServer((studio_core.TAILSCALE_IPV4, STUDIO_PORT), StudioHandler))
    except OSError as error:
        print(f"スマホ向けの待ち受けを開けませんでした: {error}", flush=True)
    return servers


def main() -> None:
    ensure_agent_token()
    refresh_tailscale_names()
    peers = ", ".join(sorted(agent_peer_ips()))
    if peers:
        print(f"合言葉なしで通す端末: {peers}", flush=True)
    else:
        print("tag:agent の端末は見つかりません。Muse には合言葉が必要です。", flush=True)
    if port_is_open(STUDIO_PORT):
        if os.environ.get("STUDIO_SKIP_DIALOG") != "1":
            open_studio_page()
            notify_already_open()
        raise SystemExit(2)
    start_comfy_if_needed()
    threading.Thread(target=listen_for_progress, daemon=True).start()
    atexit.register(stop_comfy_if_we_started)
    servers = bind_studio_servers()
    print(f"{APP_NAME}: {studio_url()}", flush=True)
    if studio_core.TAILSCALE_IPV4:
        print(f"スマホから: http://{studio_core.TAILSCALE_IPV4}:{STUDIO_PORT}", flush=True)
    if studio_core.TAILSCALE_DNS:
        print(f"スマホから（名前）: http://{studio_core.TAILSCALE_DNS}:{STUDIO_PORT}", flush=True)
    print("終了するときは、この画面で Ctrl+C を押してください。", flush=True)
    workers = []
    for server in servers:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        workers.append(worker)
    open_studio_page()
    try:
        while any(worker.is_alive() for worker in workers):
            for worker in workers:
                worker.join(0.5)
    except KeyboardInterrupt:
        print("\n終了します。", flush=True)
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()
        stop_comfy_if_we_started()


if __name__ == "__main__":
    os.chdir(ROOT)
    main()
