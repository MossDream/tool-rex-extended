"""Small local-only HTTP application. No runtime dependencies or outbound calls."""
from __future__ import annotations

import json
import mimetypes
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from .engine import Engine

MAX_BODY = 1_048_576


def create_server(engine: Engine, static_dir: Path, host="127.0.0.1", port=8765):
    static_root = static_dir.resolve()

    class Handler(BaseHTTPRequestHandler):
        server_version = "ToolRexLab/1.0"

        def _send(self, code, data, content_type="application/json; charset=utf-8"):
            if not isinstance(data, bytes):
                data = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            route = urlsplit(self.path)
            params = parse_qs(route.query)
            path = unquote(route.path)
            if path == "/api/health":
                return self._send(200, {"status": "ok", "dataset": engine.dataset.summary()})
            if path == "/api/meta":
                return self._send(200, engine.meta())
            if path == "/api/queries":
                return self._send(200, {"queries": engine.queries()})
            if path == "/api/tools":
                return self._send(200, {"tools": engine.tools(params.get("q", [""])[0])})
            if path == "/api/tool":
                tool = engine.dataset.tool_by_id.get(params.get("id", [""])[0])
                return self._send(200, tool) if tool else self._send(404, {"error": "未找到工具"})
            if path.startswith("/api/"):
                return self._send(404, {"error": "接口不存在"})
            static_path = path[len("/static/"):] if path.startswith("/static/") else path.lstrip("/")
            file_path = (static_root / ("index.html" if path == "/" else static_path)).resolve()
            if not file_path.is_relative_to(static_root) or not file_path.is_file():
                return self._send(404, {"error": "文件不存在"})
            content_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
            if content_type.startswith("text/") or content_type in {"application/javascript", "application/json"}:
                content_type += "; charset=utf-8"
            self._send(200, file_path.read_bytes(), content_type)

        def do_POST(self):
            path = urlsplit(self.path).path
            if path not in {"/api/search", "/api/evaluate"}:
                return self._send(404, {"error": "接口不存在"})
            # Browser cross-origin form submissions cannot trigger expensive jobs.
            if self.headers.get("Content-Type", "").split(";")[0].lower() != "application/json":
                return self._send(415, {"error": "请使用 application/json 请求"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length <= 0 or length > MAX_BODY:
                    return self._send(413, {"error": "请求体为空或超过 1 MiB"})
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("请求体必须是 JSON 对象")
                allowed = {"query", "query_id", "k", "fields"} if path == "/api/search" else {"k", "fields", "ablation"}
                if set(payload) - allowed:
                    raise ValueError("存在不支持的请求参数")
                if path == "/api/search" and "query" not in payload:
                    raise ValueError("缺少 query")
                result = engine.search(**payload) if path == "/api/search" else engine.evaluate(**payload)
                self._send(200, result)
            except (ValueError, UnicodeDecodeError, TypeError) as exc:
                self._send(400, {"error": str(exc)})
            except Exception:
                traceback.print_exc()
                self._send(500, {"error": "服务内部错误，请查看终端日志"})

    return ThreadingHTTPServer((host, port), Handler)
