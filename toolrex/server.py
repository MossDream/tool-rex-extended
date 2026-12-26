"""Small local-only HTTP application. No runtime dependencies or outbound calls."""
from __future__ import annotations

import errno
import json
import mimetypes
import stat
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from .diagnostics import pair_files
from .dataset import DATASET_FILES, Dataset, is_official_dataset, validate_official_scope, UnsupportedOfficialScope
from .engine import Engine

MAX_BODY = 1_048_576
DATASET_LABELS = {"demo": "原创教学样例", "pairs": "成对查询实验", "official": "官方 Tool-REX", "custom": "启动时指定的数据"}


class DatasetSelectionError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class DatasetRegistry:
    """Resolve allowlisted keys to independent, immutable dataset snapshots.

    A request without a selector always gets the original engine. Explicit
    selectors follow file changes, replacing cached engines rather than
    modifying an engine which another request may still be using.
    """

    def __init__(self, engine, dataset_dirs=None):
        if dataset_dirs is None:
            data_root = Path(__file__).resolve().parents[1] / "data"
            dataset_dirs = {"demo": data_root, "official": data_root / "official"}
        if set(dataset_dirs) - {"demo", "official"}:
            raise ValueError("数据集目录只能配置 demo 和 official")
        self._directories = {key: Path(path).resolve() for key, path in dataset_dirs.items()}
        self._startup_engine = engine
        # Paired examples share the teaching documents and are derived in memory.
        # A separately exported paired dataset can also be used as the startup set.
        self._derive_pairs = False
        if engine.dataset.manifest.get("kind") == "contrast_pairs":
            self._directories["pairs"] = engine.dataset.directory
        elif "demo" in self._directories and (self._directories["demo"] / "contrast_pairs.json").is_file():
            self._directories["pairs"] = self._directories["demo"]
            self._derive_pairs = True
        self.default_key = next((key for key, path in self._directories.items()
                                 if path == engine.dataset.directory.resolve()), "custom")
        if self.default_key == "official" or is_official_dataset(engine.dataset):
            validate_official_scope(engine.dataset)
        if self.default_key == "custom":
            self._directories["custom"] = engine.dataset.directory.resolve()
        self._cache = {}
        self._lock = threading.Lock()

    @staticmethod
    def _signature(directory, files=DATASET_FILES):
        # A few inexpensive stats per request; content hashing only happens
        # when Dataset is loaded after a change. Inodes catch atomic replaces,
        # and ctime catches same-size rewrites with preserved mtimes.
        signature = []
        for name in files:
            try:
                info = (directory / name).stat()
                signature.append((info.st_dev, info.st_ino, info.st_mode,
                                  info.st_size, info.st_mtime_ns, info.st_ctime_ns))
            except OSError as exc:
                signature.append(("error", exc.errno))
        return tuple(signature)

    def _unavailable(self, key, signature):
        label = "官方数据集" if key == "official" else DATASET_LABELS[key]
        # A directory with no dataset files is not an imported dataset. A
        # partial import or malformed file gets a distinct, honest message.
        if key == "official" and all(row == ("error", errno.ENOENT) for row in signature):
            return "官方数据集未导入"
        return f"{label}无法读取，数据文件缺失或格式无效"

    def select(self, params):
        selectors = params.get("dataset")
        if selectors is None:
            return self.default_key, self._startup_engine
        if len(selectors) != 1 or selectors[0] not in self._directories:
            raise DatasetSelectionError(400, "未知数据集，请选择可用的数据集")
        key = selectors[0]
        directory = self._directories[key]
        derive = key == "pairs" and self._derive_pairs
        files = DATASET_FILES + ("contrast_pairs.json",) if derive else DATASET_FILES
        # Only dataset discovery/loading is serialized. Searches and batch
        # evaluations retain their own engine and run outside this lock.
        with self._lock:
            signature = self._signature(directory, files)
            cached = self._cache.get(key)
            if cached is not None and cached[0] == signature:
                if cached[2] is not None:
                    raise DatasetSelectionError(503, cached[2])
                return key, cached[1]
            for _ in range(3):
                selected, error = None, None
                try:
                    if any(row[0] == "error" or not stat.S_ISREG(row[2]) for row in signature):
                        raise ValueError("missing dataset file")
                    dataset = Dataset(directory)
                    if key == "official" or is_official_dataset(dataset):
                        validate_official_scope(dataset)
                    if derive:
                        snapshot = pair_files(dataset, directory / "contrast_pairs.json")
                        dataset = Dataset(directory, files=snapshot)
                    selected = Engine(dataset)
                except UnsupportedOfficialScope as exc:
                    error = str(exc)
                except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError):
                    error = self._unavailable(key, signature)
                after = self._signature(directory, files)
                if signature == after:
                    self._cache[key] = (signature, selected, error)
                    if error is not None:
                        raise DatasetSelectionError(503, error)
                    return key, selected
                signature = after
            # Never publish a mixed snapshot observed while files were being
            # replaced. The next request can retry after the import settles.
            raise DatasetSelectionError(503, self._unavailable(key, signature))

    def describe(self):
        datasets = []
        for key in self._directories:
            entry = {"key": key, "label": DATASET_LABELS[key], "available": True}
            try:
                self.select({"dataset": [key]})
            except DatasetSelectionError as exc:
                entry.update(available=False, error=str(exc))
            datasets.append(entry)
        return {"default_dataset": self.default_key, "datasets": datasets}


def create_server(engine: Engine, static_dir: Path, host="127.0.0.1", port=8765, *, dataset_dirs=None):
    static_root = static_dir.resolve()
    registry = DatasetRegistry(engine, dataset_dirs)

    class Handler(BaseHTTPRequestHandler):
        server_version = "ToolRexLab/1.0"

        def _send(self, code, data, content_type="application/json; charset=utf-8", *, dataset_fingerprint=None):
            if not isinstance(data, bytes):
                data = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            if dataset_fingerprint is not None:
                self.send_header("X-Dataset-Fingerprint", dataset_fingerprint)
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
            params = parse_qs(route.query, keep_blank_values=True)
            path = unquote(route.path)
            if path == "/api/datasets":
                return self._send(200, registry.describe())
            if path in {"/api/health", "/api/meta", "/api/queries", "/api/tools", "/api/tool"}:
                try:
                    dataset_key, selected_engine = registry.select(params)
                except DatasetSelectionError as exc:
                    return self._send(exc.status, {"error": str(exc)})
                fingerprint = selected_engine.dataset.fingerprint
            if path == "/api/health":
                return self._send(200, {"status": "ok", "dataset": selected_engine.dataset.summary()}, dataset_fingerprint=fingerprint)
            if path == "/api/meta":
                return self._send(200, {**selected_engine.meta(), "dataset_key": dataset_key}, dataset_fingerprint=fingerprint)
            if path == "/api/queries":
                return self._send(200, {"queries": selected_engine.queries()}, dataset_fingerprint=fingerprint)
            if path == "/api/tools":
                return self._send(200, {"tools": selected_engine.tools(params.get("q", [""])[0])}, dataset_fingerprint=fingerprint)
            if path == "/api/tool":
                tool = selected_engine.dataset.tool_by_id.get(params.get("id", [""])[0])
                return self._send(200 if tool else 404, tool or {"error": "未找到工具"}, dataset_fingerprint=fingerprint)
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
            route = urlsplit(self.path)
            path = route.path
            if path not in {"/api/search", "/api/evaluate"}:
                return self._send(404, {"error": "接口不存在"})
            # Browser cross-origin form submissions cannot trigger expensive jobs.
            if self.headers.get("Content-Type", "").split(";")[0].lower() != "application/json":
                return self._send(415, {"error": "请使用 application/json 请求"})
            try:
                _, selected_engine = registry.select(parse_qs(route.query, keep_blank_values=True))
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
                result = selected_engine.search(**payload) if path == "/api/search" else selected_engine.evaluate(**payload)
                self._send(200, result, dataset_fingerprint=selected_engine.dataset.fingerprint)
            except DatasetSelectionError as exc:
                self._send(exc.status, {"error": str(exc)})
            except (ValueError, UnicodeDecodeError, TypeError) as exc:
                self._send(400, {"error": str(exc)})
            except Exception:
                traceback.print_exc()
                self._send(500, {"error": "服务内部错误，请查看终端日志"})

    return ThreadingHTTPServer((host, port), Handler)
