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
import train_api
import studio_civitai
import studio_creator
import studio_generate
import studio_jobs
import studio_models
from studio_core import CLIENT_ID, COMFY_DIR, COMFY_URL, OUTPUT_DIR, STATIC_DIR, STUDIO_HOST, STUDIO_PORT, _jobs_lock, _progress_state, _refine_jobs, _refine_lock, _stage, agent_peer_ips, comfy_is_up, comfy_json, read_agent_token, save_extra_word, start_comfy_if_needed, studio_hosts


class StudioHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        if str(args[1:2]) not in {"('200',)", "('304',)"}:
            super().log_message(fmt, *args)

    def log_error(self, fmt: str, *args) -> None:
        if args and args[0] == 404:
            return
        super().log_error(fmt, *args)

    def bearer_token(self) -> str:
        header = self.headers.get("Authorization") or ""
        scheme, _, value = header.partition(" ")
        if scheme.lower() != "bearer":
            return ""
        return value.strip()

    def client_ip(self) -> str:
        host = str(self.client_address[0] if self.client_address else "")
        if host.startswith("::ffff:"):
            return host.removeprefix("::ffff:")
        return host

    def agent_authorized(self) -> bool:
        presented = self.bearer_token()
        expected = read_agent_token()
        if presented and expected and hmac.compare_digest(presented, expected):
            return True
        # 合言葉をチャットに出さず、tag:agent の端末だけを通す。
        return self.client_ip() in agent_peer_ips()

    def reject_agent(self) -> None:
        self.send_json({"error": "合言葉が違います。"}, status=401)

    def for_agent(self, payload: dict) -> dict:
        images = payload.get("images")
        if not images:
            return payload
        copied = dict(payload)
        copied["images"] = []
        for image in images:
            item = dict(image)
            query = urllib.parse.urlparse(str(item.get("url") or "")).query
            if query:
                item["url"] = "/api/agent/image?" + query
            copied["images"].append(item)
        return copied

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/agent/options":
            if not self.agent_authorized():
                self.reject_agent()
                return
            self.send_json(studio_models.list_options())
            return
        if parsed.path.startswith("/api/agent/jobs/"):
            if not self.agent_authorized():
                self.reject_agent()
                return
            prompt_id = parsed.path.removeprefix("/api/agent/jobs/")
            self.send_json(self.for_agent(studio_jobs.job_status(prompt_id)))
            return
        if parsed.path == "/api/agent/image":
            if not self.agent_authorized():
                self.reject_agent()
                return
            self.send_image(urllib.parse.parse_qs(parsed.query))
            return
        if parsed.path == "/api/options":
            self.send_json(studio_models.list_options())
            return
        if parsed.path == "/api/jobs":
            self.send_json(studio_jobs.job_list())
            return
        if parsed.path.startswith("/api/jobs/"):
            prompt_id = parsed.path.removeprefix("/api/jobs/")
            self.send_json(studio_jobs.job_status(prompt_id))
            return
        if parsed.path == "/api/image":
            self.send_image(urllib.parse.parse_qs(parsed.query))
            return
        if parsed.path == "/api/video-file":
            self.send_video(urllib.parse.parse_qs(parsed.query))
            return
        if parsed.path == "/api/train/history":
            if not self.from_studio_get():
                self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
                return
            self.send_json({"datasets": train_api.list_history(), "tasks": train_api.list_tasks(), "loras": studio_creator.atelier_loras()})
            return
        if parsed.path == "/api/train/status":
            if not self.from_studio_get():
                self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
                return
            self.send_json(train_api.job_status())
            return
        if parsed.path == "/api/train/dataset":
            query = urllib.parse.parse_qs(parsed.query)
            if not self.from_studio_get():
                self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
                return
            try:
                self.send_json(train_api.dataset_view((query.get("id") or [""])[0]))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
            return
        if parsed.path == "/api/train/preview":
            query = urllib.parse.parse_qs(parsed.query)
            if not self.from_studio_get():
                self.send_error(403)
                return
            try:
                path = train_api.preview_file((query.get("dataset") or [""])[0], (query.get("name") or [""])[0])
            except ValueError:
                self.send_error(404)
                return
            data = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return
        if parsed.path == "/api/train/image":
            query = urllib.parse.parse_qs(parsed.query)
            if not self.from_studio_get():
                self.send_error(403)
                return
            try:
                path = train_api.image_file((query.get("dataset") or [""])[0], (query.get("name") or [""])[0])
            except ValueError:
                self.send_error(404)
                return
            data = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return
        if parsed.path == "/api/creator/works":
            if not self.from_studio_get():
                self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
                return
            query = urllib.parse.parse_qs(parsed.query)
            try:
                offset = max(0, int((query.get("offset") or ["0"])[0]))
                limit = max(1, min(60, int((query.get("limit") or ["30"])[0])))
            except ValueError:
                offset, limit = 0, 30
            self.send_json(studio_creator.creator_works(
                (query.get("creator") or [""])[0], offset, limit,
                (query.get("checkpoint") or [""])[0], (query.get("lora") or [""])[0]))
            return
        if parsed.path == "/api/creator/work":
            if not self.from_studio_get():
                self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
                return
            query = urllib.parse.parse_qs(parsed.query)
            detail = studio_creator.creator_work_detail((query.get("filename") or [""])[0])
            if detail is None:
                self.send_json({"error": "作品が見つかりませんでした。"}, status=404)
                return
            self.send_json(detail)
            return
        if parsed.path == "/api/creator/models":
            if not self.from_studio_get():
                self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
                return
            self.send_json(studio_creator.creator_models())
            return
        if parsed.path == "/api/creator/thumb":
            query = urllib.parse.parse_qs(parsed.query)
            try:
                width = int((query.get("w") or ["480"])[0])
            except ValueError:
                width = 480
            found = studio_creator.creator_thumb((query.get("filename") or [""])[0], width)
            if found is None:
                self.send_error(404)
                return
            data, content_type = found
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return
        if parsed.path == "/api/creator/frames":
            if not self.from_studio_get():
                self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
                return
            self.send_json(studio_creator.work_frames_state())
            return
        if parsed.path == "/api/creator/deco":
            if not self.from_studio_get():
                self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
                return
            self.send_json(studio_creator.deco_state())
            return
        if parsed.path == "/api/creator/civitai":
            if not self.from_studio_get():
                self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
                return
            self.send_json(studio_civitai.civitai_catalog())
            return
        if parsed.path == "/api/creator/civitai-model":
            if not self.from_studio_get():
                self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
                return
            query = urllib.parse.parse_qs(parsed.query)
            try:
                detail = studio_civitai.civitai_model_detail((query.get("model_id") or [""])[0])
            except RuntimeError as error:
                self.send_json({"error": str(error)}, status=502)
                return
            if detail is None:
                self.send_json({"error": "モデルが見つかりませんでした。"}, status=404)
                return
            self.send_json(detail)
            return
        if parsed.path == "/api/creator/civitai-search":
            if not self.from_studio_get():
                self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
                return
            query = urllib.parse.parse_qs(parsed.query)
            try:
                self.send_json(studio_civitai.civitai_search((query.get("q") or [""])[0]))
            except RuntimeError as error:
                self.send_json({"error": str(error)}, status=502)
                return
            return
        if parsed.path == "/api/creator/civitai-feed":
            if not self.from_studio_get():
                self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
                return
            query = urllib.parse.parse_qs(parsed.query)
            try:
                feed_limit = int((query.get("limit") or ["100"])[0])
            except ValueError:
                feed_limit = 100
            self.send_json(studio_civitai.civitai_feed((query.get("sort") or ["newest"])[0], feed_limit))
            return
        if parsed.path == "/api/creator/civitai-download":
            if not self.from_studio_get():
                self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
                return
            query = urllib.parse.parse_qs(parsed.query)
            job = studio_civitai.civitai_download_status((query.get("id") or [""])[0])
            if job is None:
                self.send_json({"error": "ダウンロードジョブが見つかりませんでした。"}, status=404)
                return
            self.send_json(job)
            return
        self.send_static(parsed.path)

    def request_host(self) -> str:
        return (self.headers.get("Host") or "").split(",")[0].strip().lower()

    def request_origin(self) -> str:
        return (self.headers.get("Origin") or "").strip().rstrip("/").lower()

    def from_local_screen(self) -> bool:
        host = f"{STUDIO_HOST}:{STUDIO_PORT}"
        return self.request_host() == host and self.request_origin() == f"http://{host}"

    def from_studio_screen(self) -> bool:
        """別のサイトからの操作は拒む。Origin を付けないスマホブラウザも、この画面なら受け付ける。"""
        host = self.request_host()
        if host not in studio_hosts():
            return False
        origin = self.request_origin()
        return origin in {"", "null", f"http://{host}"}

    def from_studio_get(self) -> bool:
        """GET は Origin が付かないブラウザがある。別のサイトからの Origin は拒む。"""
        host = self.request_host()
        if host not in studio_hosts():
            return False
        origin = self.request_origin()
        return origin in {"", f"http://{host}"}

    def read_json_object(self, *, local_only: bool = False) -> dict | None:
        if local_only:
            allowed = self.from_local_screen()
            denied = "保存フォルダを開くのは、このPCの画面からだけです。"
        else:
            allowed = self.from_studio_screen()
            denied = "この操作は Atelier R の画面からだけ受け付けます。"
        if not allowed:
            self.send_json({"error": denied}, status=403)
            return None
        return self.read_body_object()

    def read_agent_json(self) -> dict | None:
        if not self.agent_authorized():
            self.reject_agent()
            return None
        return self.read_body_object()

    def read_body_object(self) -> dict | None:
        content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if content_type != "application/json":
            self.send_json({"error": "送信形式が正しくありません。"}, status=415)
            return None
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self.send_json({"error": "送信内容を読めませんでした。"}, status=400)
            return None
        if length < 0 or length > 100_000:
            self.send_json({"error": "送信データが大きすぎます。"}, status=400)
            return None
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.send_json({"error": "送信内容を読めませんでした。"}, status=400)
            return None
        if not isinstance(body, dict):
            self.send_json({"error": "送信内容を読めませんでした。"}, status=400)
            return None
        return body

    def read_model_card(self) -> dict | None:
        if not self.from_studio_screen():
            self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
            return None
        content_type = self.headers.get("Content-Type") or ""
        if "multipart/form-data" not in content_type.lower():
            self.send_json({"error": "送信形式が正しくありません。"}, status=415)
            return None
        boundary = ""
        for piece in content_type.split(";"):
            piece = piece.strip()
            if piece.lower().startswith("boundary="):
                boundary = piece.split("=", 1)[1].strip().strip('"')
        if not boundary:
            self.send_json({"error": "送信形式が正しくありません。"}, status=400)
            return None
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self.send_json({"error": "送信内容を読めませんでした。"}, status=400)
            return None
        if length <= 0 or length > 6_000_000:
            self.send_json({"error": "画像が大きすぎます。5MBまでです。"}, status=400)
            return None
        return studio_models.parse_multipart(self.rfile.read(length), boundary)

    def do_POST(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/random-prompt":
            body = self.read_json_object()
            if body is None:
                return
            current = body.get("prompt") or ""
            hints = body.get("hints") or []
            loras = body.get("loras") or []
            if not isinstance(current, str) or not isinstance(hints, list) or not isinstance(loras, list):
                self.send_json({"error": "文章を読めませんでした。"}, status=400)
                return
            self.send_json(studio_generate.build_random_prompt(current[:4000], hints, loras))
            return
        if path == "/api/extra-words":
            body = self.read_json_object()
            if body is None:
                return
            try:
                words = save_extra_word(str(body.get("word") or ""), remove=bool(body.get("remove")))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            except OSError:
                self.send_json({"error": "言葉を保存できませんでした。"}, status=500)
                return
            self.send_json({"extra_words": words})
            return
        if path == "/api/model-card":
            fields = self.read_model_card()
            if fields is None:
                return
            image = fields.get("image")
            image_bytes = image.get("data") if isinstance(image, dict) else None
            if image_bytes == b"":
                image_bytes = None
            try:
                saved = studio_models.save_model_card(
                    str(fields.get("kind") or ""),
                    str(fields.get("id") or ""),
                    str(fields.get("url") or ""),
                    image_bytes,
                )
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            except RuntimeError:
                self.send_json({"error": "モデル一覧を確認できませんでした。"}, status=502)
                return
            self.send_json(saved)
            return
        if path == "/api/creator/work-frame":
            body = self.read_json_object()
            if body is None:
                return
            try:
                saved = studio_creator.set_work_frame(str(body.get("filename") or ""), str(body.get("frame") or ""))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            except OSError:
                self.send_json({"error": "フレームを保存できませんでした。"}, status=500)
                return
            self.send_json(saved)
            return
        if path == "/api/creator/deco-gacha":
            body = self.read_json_object()
            if body is None:
                return
            try:
                saved = studio_creator.deco_gacha(str(body.get("box") or ""))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            except OSError:
                self.send_json({"error": "保存できませんでした。"}, status=500)
                return
            self.send_json(saved)
            return
        if path == "/api/creator/deco-buy":
            body = self.read_json_object()
            if body is None:
                return
            try:
                saved = studio_creator.deco_buy(str(body.get("frame") or ""))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            except OSError:
                self.send_json({"error": "保存できませんでした。"}, status=500)
                return
            self.send_json(saved)
            return
        if path == "/api/creator/deco-exchange":
            body = self.read_json_object()
            if body is None:
                return
            try:
                saved = studio_creator.deco_exchange(str(body.get("frame") or ""))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            except OSError:
                self.send_json({"error": "保存できませんでした。"}, status=500)
                return
            self.send_json(saved)
            return
        if path == "/api/creator/civitai-download":
            body = self.read_json_object()
            if body is None:
                return
            try:
                started = studio_civitai.start_civitai_download(str(body.get("model_id") or ""), str(body.get("version_id") or ""))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            self.send_json(started)
            return
        if path == "/api/lora-negative":
            body = self.read_json_object()
            if body is None:
                return
            try:
                saved = studio_models.set_lora_negative(str(body.get("id") or ""), str(body.get("negative") or ""))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            except OSError:
                self.send_json({"error": "避けたい内容を保存できませんでした。"}, status=500)
                return
            self.send_json(saved)
            return
        if path == "/api/train/dataset":
            body = self.read_json_object()
            if body is None:
                return
            try:
                dataset_id = str(body.get("id") or "")
                if dataset_id:
                    saved = train_api.update_dataset(dataset_id, str(body.get("name") or ""), str(body.get("goal") or ""), str(body.get("trigger") or ""))
                else:
                    saved = train_api.create_dataset(str(body.get("name") or ""), str(body.get("goal") or ""), str(body.get("trigger") or ""))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            self.send_json(saved)
            return
        if path == "/api/train/image":
            fields = self.read_train_image()
            if fields is None:
                return
            image = fields.get("image")
            data = image.get("data") if isinstance(image, dict) else None
            try:
                saved = train_api.add_image(str(fields.get("dataset") or ""), data or b"")
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            self.send_json(saved)
            return
        if path == "/api/train/caption":
            body = self.read_json_object()
            if body is None:
                return
            try:
                train_api.write_caption(str(body.get("dataset") or ""), str(body.get("name") or ""), str(body.get("text") or ""))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            self.send_json({"ok": True})
            return
        if path == "/api/train/delete-image":
            body = self.read_json_object()
            if body is None:
                return
            try:
                train_api.delete_image(str(body.get("dataset") or ""), str(body.get("name") or ""))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            self.send_json({"ok": True})
            return
        if path == "/api/train/autotag":
            body = self.read_json_object()
            if body is None:
                return
            try:
                saved = train_api.autotag(
                    str(body.get("dataset") or ""),
                    trigger=str(body.get("trigger") or ""),
                    goal=str(body.get("goal") or ""),
                    drop_face=bool(body.get("drop_face")),
                    overwrite=bool(body.get("overwrite")),
                )
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            except Exception as error:
                print(f"自動タグ付けに失敗しました: {error}", flush=True)
                self.send_json({"error": "自動の説明を付けられませんでした。通信を確認してもう一度押してください。"}, status=500)
                return
            self.send_json(saved)
            return
        if path == "/api/train/tags":
            body = self.read_json_object()
            if body is None:
                return
            try:
                saved = train_api.edit_tags(
                    str(body.get("dataset") or ""),
                    name=str(body.get("name") or ""),
                    action=str(body.get("action") or ""),
                    tag=str(body.get("tag") or ""),
                )
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            self.send_json(saved)
            return
        if path == "/api/train/trigger":
            body = self.read_json_object()
            if body is None:
                return
            try:
                saved = studio_models.change_lora_triggers(
                    str(body.get("id") or ""),
                    str(body.get("word") or body.get("trigger") or ""),
                    remove=bool(body.get("remove")),
                )
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            self.send_json(saved)
            return
        if path == "/api/train/name":
            body = self.read_json_object()
            if body is None:
                return
            try:
                saved = studio_models.set_lora_name(str(body.get("id") or ""), str(body.get("name") or ""))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            self.send_json(saved)
            return
        if path == "/api/train/delete-lora":
            body = self.read_json_object()
            if body is None:
                return
            try:
                saved = studio_models.delete_atelier_lora(str(body.get("id") or ""))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            self.send_json(saved)
            return
        if path == "/api/train/start":
            body = self.read_json_object()
            if body is None:
                return
            try:
                self.begin_training(body)
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
            return
        if path == "/api/train/keep":
            body = self.read_json_object()
            if body is None:
                return
            try:
                saved = train_api.take_candidates(str(body.get("dataset") or ""), body.get("files"))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            names = []
            for item in saved:
                name = str(item["name"])
                image = item.get("image")
                names.append(name)
                if not image:
                    continue
                for _ in range(5):
                    try:
                        studio_models.save_model_card("loras", name, "", image)
                        break
                    except ValueError:
                        time.sleep(1)
                    except Exception as error:
                        print(f"保存した LoRA のサムネイルを付けられませんでした: {error}", flush=True)
                        break
            self.send_json({"ok": True, "saved": names})
            return
        if path == "/api/train/stop":
            if self.read_json_object() is None:
                return
            self.send_json(train_api.stop_training())
            return
        if path == "/api/jobs/cancel":
            body = self.read_json_object()
            if body is None:
                return
            try:
                self.send_json(studio_jobs.cancel_prompt(str(body.get("prompt_id") or "")))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
            return
        if path == "/api/images/finish":
            body = self.read_json_object()
            if body is None:
                return
            try:
                self.send_json(studio_jobs.finish_output_image(body))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
            return
        if path == "/api/images/delete":
            body = self.read_json_object()
            if body is None:
                return
            try:
                self.send_json(studio_jobs.delete_output_images(body.get("images")))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
            return
        if path == "/api/open-folder":
            if self.read_json_object(local_only=True) is None:
                return
            OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            os.startfile(OUTPUT_DIR)
            self.send_json({"ok": True, "path": str(OUTPUT_DIR)})
            return
        if path == "/api/video/upload":
            form = self.read_train_image()
            if form is None:
                return
            file = form.get("image")
            if not isinstance(file, dict) or not file.get("data"):
                self.send_json({"error": "画像が届きませんでした。"}, status=400)
                return
            ext = Path(str(file.get("filename") or "")).suffix.lower()
            if ext not in {".png", ".jpg", ".jpeg", ".webp"}:
                ext = ".png"
            name = "vstart_" + secrets.token_hex(6) + ext
            input_dir = COMFY_DIR / "input"
            input_dir.mkdir(parents=True, exist_ok=True)
            (input_dir / name).write_bytes(file["data"])
            self.send_json({"name": name})
            return
        if path == "/api/video/generate":
            body = self.read_json_object()
            if body is not None:
                self.begin_video_generation(body)
            return
        if path == "/api/agent/generate":
            body = self.read_agent_json()
            if body is not None:
                self.begin_generation(body, for_muse=True)
            return
        if path != "/api/generate":
            self.send_error(404)
            return
        body = self.read_json_object()
        if body is None:
            return
        self.begin_generation(body, for_muse=False)

    def begin_generation(self, body: dict, *, for_muse: bool) -> None:
        token = None
        if not for_muse:
            try:
                token = studio_jobs.reserve_studio_job()
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
        try:
            prefix = "muse/studio" if for_muse else "studio"
            extras: dict = {}
            graph, seed, size = studio_generate.build_graph(body, prefix, extras, fill_negative=for_muse, for_muse=for_muse)
            result = comfy_json("POST", "/prompt", {"prompt": graph, "client_id": CLIENT_ID})
        except ValueError as error:
            if token:
                studio_jobs.cancel_studio_job(token)
            print(f"生成を始められませんでした: {error}", flush=True)
            self.send_json({"error": str(error)}, status=400)
            return
        except RuntimeError as error:
            if token:
                studio_jobs.cancel_studio_job(token)
            self.send_json({"error": "生成を開始できませんでした。" + str(error)[:300]}, status=502)
            return
        prompt_id = result.get("prompt_id")
        if not prompt_id or result.get("node_errors"):
            if token:
                studio_jobs.cancel_studio_job(token)
            self.send_json({"error": "ワークフローを開始できませんでした。"}, status=502)
            return
        studio_jobs.remember_job(prompt_id, seed, "muse" if for_muse else "studio", token,
                                 summary=studio_jobs.job_summary(body, size, str(body.get("mode") or "create")))
        spec = extras.pop("_spec", None)
        face_refine = body.get("face_refine")
        if isinstance(face_refine, str):
            face_refine = face_refine.strip().lower() in {"true", "1", "yes"}
        color_grade = body.get("color_grade")
        if isinstance(color_grade, str):
            color_grade = color_grade.strip().lower()
        if color_grade not in ("v4", "v5"):
            color_grade = None
        want_refine = bool(face_refine) and spec is not None
        # 顔リファイン／色グレーディングは、エージェント経路と画面経路で共通に受ける。
        if (want_refine or color_grade) and str(body.get("mode") or "create") == "create":
            with _refine_lock:
                _refine_jobs[prompt_id] = {
                    "spec": spec,
                    "state": "waiting",
                    "images": [],
                    "refine": want_refine,
                    "grade": color_grade,
                }
        payload = {"prompt_id": prompt_id, "seed": seed, "width": size[0], "height": size[1], **extras}
        if for_muse:
            payload["status_url"] = f"/api/agent/jobs/{prompt_id}"
        self.send_json(payload)

    def begin_video_generation(self, body: dict) -> None:
        try:
            token = studio_jobs.reserve_studio_job()
        except ValueError as error:
            self.send_json({"error": str(error)}, status=400)
            return
        try:
            start_comfy_if_needed()
            for _ in range(60):
                if comfy_is_up():
                    break
                time.sleep(2)
            graph, seed, size = studio_generate.build_video_graph(body, "studio")
            result = comfy_json("POST", "/prompt", {"prompt": graph, "client_id": CLIENT_ID})
        except ValueError as error:
            studio_jobs.cancel_studio_job(token)
            self.send_json({"error": str(error)}, status=400)
            return
        except RuntimeError as error:
            studio_jobs.cancel_studio_job(token)
            self.send_json({"error": "動画生成を開始できませんでした。" + str(error)[:300]}, status=502)
            return
        prompt_id = result.get("prompt_id")
        if not prompt_id or result.get("node_errors"):
            studio_jobs.cancel_studio_job(token)
            self.send_json({"error": "ワークフローを開始できませんでした。"}, status=502)
            return
        studio_jobs.remember_job(prompt_id, seed, "studio", token,
                                 summary=studio_jobs.job_summary(body, size, "video"))
        self.send_json({"prompt_id": prompt_id, "seed": seed, "width": size[0], "height": size[1]})

    def read_train_image(self) -> dict | None:
        if not self.from_studio_screen():
            self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
            return None
        content_type = self.headers.get("Content-Type") or ""
        if "multipart/form-data" not in content_type.lower():
            self.send_json({"error": "送信形式が正しくありません。"}, status=415)
            return None
        boundary = ""
        for piece in content_type.split(";"):
            piece = piece.strip()
            if piece.lower().startswith("boundary="):
                boundary = piece.split("=", 1)[1].strip().strip('"')
        if not boundary:
            self.send_json({"error": "送信形式が正しくありません。"}, status=400)
            return None
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self.send_json({"error": "送信内容を読めませんでした。"}, status=400)
            return None
        if length <= 0 or length > 12_000_000:
            self.send_json({"error": "画像が大きすぎます。1枚12MBまでです。"}, status=400)
            return None
        return studio_models.parse_multipart(self.rfile.read(length), boundary)

    def begin_training(self, body: dict) -> None:
        try:
            queue = comfy_json("GET", "/queue")
        except RuntimeError as error:
            raise ValueError("画像エンジンに接続できませんでした。") from error
        if not isinstance(queue, dict):
            raise ValueError("画像エンジンの様子を確認できませんでした。")
        if queue.get("queue_running") or queue.get("queue_pending"):
            raise ValueError("生成が終わるまで待ってから、学習を始めてください。")
        checkpoint_name = str(body.get("checkpoint") or "")
        checkpoint = studio_models.model_file("checkpoints", checkpoint_name)
        if checkpoint is None or studio_models.model_base("checkpoints", checkpoint_name) != "sdxl":
            raise ValueError("SDXL の基礎モデルを選んでください。")
        try:
            comfy_json("POST", "/free", {"unload_models": True, "free_memory": True})
        except RuntimeError:
            pass
        spec = dict(body)
        spec["checkpoint"] = str(checkpoint)
        self.send_json(train_api.start_training(spec))

    def view_params(self, query: dict) -> str | None:
        """ComfyUI /view への転送パラメータを検証して組み立てる。不正なら None。

        filename は名前だけ、subfolder は「..」や絶対パスを含まない相対パスだけ、
        type は ComfyUI の決まった区分だけを通す（output_image_path と同じ水準）。
        作品索引の表示名（muse/作品名）は、明示の subfolder が無いときに限り
        サブフォルダ指定へ読み替える（ビューア・作品詳細が表示名のまま渡すため）。
        """
        filename = (query.get("filename") or [""])[0]
        subfolder = (query.get("subfolder") or [""])[0].replace("\\", "/").strip("/")
        if filename.startswith("muse/") and not subfolder:
            subfolder = "muse"
            filename = filename[len("muse/"):]
        if not filename or Path(filename).name != filename or filename.startswith("."):
            return None
        parts = [part for part in subfolder.split("/") if part] if subfolder else []
        if any(part in {".", ".."} for part in parts):
            return None
        view_type = (query.get("type") or ["output"])[0]
        if view_type not in {"output", "temp", "input"}:
            return None
        return urllib.parse.urlencode(
            {"filename": filename, "subfolder": "/".join(parts), "type": view_type}
        )

    def send_video(self, query: dict) -> None:
        params = self.view_params(query)
        if params is None:
            self.send_error(400)
            return
        try:
            with urllib.request.urlopen(f"{COMFY_URL}/view?{params}", timeout=30) as response:
                data = response.read()
                content_type = response.headers.get("Content-Type", "video/mp4")
        except (OSError, urllib.error.URLError):
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, payload: dict, status: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def send_image(self, query: dict) -> None:
        params = self.view_params(query)
        if params is None:
            self.send_error(400)
            return
        try:
            with urllib.request.urlopen(f"{COMFY_URL}/view?{params}", timeout=30) as response:
                data = response.read()
                content_type = response.headers.get("Content-Type", "image/png")
        except (OSError, urllib.error.URLError):
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def send_static(self, path: str) -> None:
        relative = "index.html" if path in {"", "/", "/lora"} else path.lstrip("/")
        file_path = (STATIC_DIR / relative).resolve()
        if STATIC_DIR.resolve() not in file_path.parents and file_path != STATIC_DIR.resolve():
            self.send_error(404)
            return
        if not file_path.is_file():
            self.send_error(404)
            return
        data = file_path.read_bytes()
        content_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)


def note_progress(message: dict) -> None:
    kind = message.get("type")
    data = message.get("data") or {}
    prompt_id = data.get("prompt_id")
    if not prompt_id:
        return
    with _jobs_lock:
        if kind == "progress":
            _progress_state[prompt_id] = {"value": data.get("value") or 0, "max": data.get("max") or 0}
            _stage[prompt_id] = "画像を描いています"
        elif kind == "executing":
            node = str(data.get("node") or "")
            if node in {"1", "2"} or (node.isdigit() and 20 <= int(node) <= 29):
                _stage[prompt_id] = "モデルを読み込んでいます"
            elif node == "11":
                _stage[prompt_id] = "元の絵を読み込んでいます"
            elif node in {"12", "13", "14"}:
                _stage[prompt_id] = "元の絵を取り込んでいます"
            elif node == "15":
                _stage[prompt_id] = "周りに余白を足しています"
            elif node in {"16", "17", "18", "19", "21", "22", "23"}:
                _stage[prompt_id] = "元の絵の位置を合わせています"
            elif node == "7":
                _stage[prompt_id] = "画像を描いています"
            elif node == "10":
                _stage[prompt_id] = "指定サイズまで拡大しています"
            elif node in {"8", "9"}:
                _stage[prompt_id] = "画像を保存しています"
            elif node:
                _stage[prompt_id] = "準備しています"


def take_bytes(sock: socket.socket, buf: bytes, size: int) -> bytes | None:
    while len(buf) < size:
        chunk = sock.recv(65536)
        if not chunk:
            return None
        buf += chunk
    return buf


def read_ws_frame(sock: socket.socket, buf: bytes) -> tuple[tuple[int, bytes] | None, bytes]:
    buf = take_bytes(sock, buf, 2)
    if buf is None:
        return None, b""
    first, second = buf[0], buf[1]
    buf = buf[2:]
    opcode = first & 0x0F
    length = second & 0x7F
    if length == 126:
        buf = take_bytes(sock, buf, 2)
        if buf is None:
            return None, b""
        length = struct.unpack("!H", buf[:2])[0]
        buf = buf[2:]
    elif length == 127:
        buf = take_bytes(sock, buf, 8)
        if buf is None:
            return None, b""
        length = struct.unpack("!Q", buf[:8])[0]
        buf = buf[8:]
    if length > 16_000_000:
        return None, b""
    buf = take_bytes(sock, buf, length)
    if buf is None:
        return None, b""
    return (opcode, buf[:length]), buf[length:]


def send_ws_frame(sock: socket.socket, opcode: int, payload: bytes) -> None:
    mask = os.urandom(4)
    header = bytes([0x80 | opcode])
    size = len(payload)
    if size < 126:
        header += bytes([0x80 | size])
    elif size < 65536:
        header += bytes([0x80 | 126]) + struct.pack("!H", size)
    else:
        header += bytes([0x80 | 127]) + struct.pack("!Q", size)
    masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
    sock.sendall(header + mask + masked)


def listen_for_progress() -> None:
    while True:
        try:
            if not comfy_is_up():
                time.sleep(1)
                continue
            sock = socket.create_connection(("127.0.0.1", 8188), timeout=10)
            key = base64.b64encode(os.urandom(16)).decode()
            request = (
                f"GET /ws?clientId={CLIENT_ID} HTTP/1.1\r\n"
                "Host: 127.0.0.1:8188\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\n"
                "Sec-WebSocket-Version: 13\r\n\r\n"
            )
            sock.sendall(request.encode())
            handshake = b""
            while b"\r\n\r\n" not in handshake:
                chunk = sock.recv(4096)
                if not chunk:
                    raise OSError("websocket handshake failed")
                handshake += chunk
            if b" 101 " not in handshake.split(b"\r\n", 1)[0]:
                raise OSError("websocket upgrade failed")
            buf = handshake.split(b"\r\n\r\n", 1)[1]
            sock.settimeout(None)
            while True:
                frame, buf = read_ws_frame(sock, buf)
                if frame is None:
                    break
                opcode, payload = frame
                if opcode == 0x8:
                    break
                if opcode == 0x9:
                    send_ws_frame(sock, 0xA, payload)
                    continue
                if opcode != 0x1:
                    continue
                note_progress(json.loads(payload.decode("utf-8")))
        except (OSError, json.JSONDecodeError, TimeoutError):
            time.sleep(1)
