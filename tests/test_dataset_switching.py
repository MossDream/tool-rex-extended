"""HTTP regression tests for per-request dataset selection and live imports."""
import http.client
import json
import os
import shutil
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from toolrex.dataset import Dataset, OFFICIAL_SCOPE_ERROR, OFFICIAL_TASKS, UnsupportedOfficialScope
from toolrex.engine import Engine
from toolrex.server import DatasetRegistry, create_server
import app
import evaluate
import contextlib
import io

ROOT = Path(__file__).resolve().parents[1]


def write_dataset(directory, key, revision="a"):
    directory.mkdir(parents=True, exist_ok=True)
    documents = {
        "manifest.json": {
            "id": key, "label": f"{key}-{revision}",
            "fields": [{"key": "function", "label": "功能"}],
            "default_fields": ["function"],
        },
        "tools.json": [
            {"id": f"{key}-target", "name": f"{key}-{revision}",
             "description": "find weather forecast", "profile": {"function": "weather"}},
            {"id": f"{key}-other", "name": "calendar", "description": "schedule a meeting", "profile": {}},
        ],
        "queries.json": [
            {"id": f"{key}-query", "text": "find weather forecast",
             "labels": [{"id": f"{key}-target", "relevance": 1}]},
        ],
    }
    if key == "official":
        documents["manifest.json"].update(kind="official_subset", tasks=list(OFFICIAL_TASKS))
        documents["tools.json"].extend({"id": f"official-filler-{i}", "name": "unused", "description": "unrelated", "profile": {}} for i in range(260))
        documents["queries.json"][0]["task"] = OFFICIAL_TASKS[0]
        documents["queries.json"].extend({"id": f"official-query-{i}", "text": "find weather forecast", "task": OFFICIAL_TASKS[i // 12], "labels": [{"id": "official-target", "relevance": 1}]} for i in range(1, 36))
    for filename, document in documents.items():
        (directory / filename).write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")


class DatasetSwitchingTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.directories = {key: self.root / key for key in ("demo", "official")}
        for key, directory in self.directories.items():
            write_dataset(directory, key)
        self.startup = Engine(Dataset(self.directories["demo"]))
        self.servers = []
        self.server = self.start_server(self.startup)

    def tearDown(self):
        for server, thread in self.servers:
            server.shutdown()
            server.server_close()
            thread.join()
        self.temporary.cleanup()

    def start_server(self, engine, **kwargs):
        server = create_server(engine, ROOT / "static", port=0,
                               dataset_dirs=kwargs.pop("dataset_dirs", self.directories), **kwargs)
        server.RequestHandlerClass.log_message = lambda *args: None
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.servers.append((server, thread))
        return server

    def request(self, method, path, payload=None, server=None, include_headers=False):
        connection = http.client.HTTPConnection("127.0.0.1", (server or self.server).server_port, timeout=10)
        body = None if payload is None else json.dumps(payload)
        headers = {} if body is None else {"Content-Type": "application/json"}
        try:
            connection.request(method, path, body, headers)
            response = connection.getresponse()
            result = response.status, json.loads(response.read())
            return (*result, dict(response.getheaders())) if include_headers else result
        finally:
            connection.close()

    def test_dataset_listing_and_startup_key(self):
        status, result = self.request("GET", "/api/datasets")
        self.assertEqual(status, 200)
        self.assertEqual(result["default_dataset"], "demo")
        self.assertEqual({row["key"] for row in result["datasets"]}, {"demo", "official"})
        self.assertTrue(all(row["available"] for row in result["datasets"]))
        self.assertTrue(all(set(row) == {"key", "label", "available"} for row in result["datasets"]))
        self.assertNotIn(str(self.root), json.dumps(result))
        status, meta, headers = self.request("GET", "/api/meta", include_headers=True)
        self.assertEqual(status, 200)
        self.assertEqual(meta["dataset_key"], "demo")
        self.assertEqual(meta["dataset"]["fingerprint"], self.startup.dataset.fingerprint)
        self.assertEqual(headers["X-Dataset-Fingerprint"], self.startup.dataset.fingerprint)

    def test_all_get_endpoints_select_requested_dataset(self):
        for key in self.directories:
            with self.subTest(dataset=key):
                fingerprint = Dataset(self.directories[key]).fingerprint
                for path in ("meta", "health"):
                    status, result, headers = self.request("GET", f"/api/{path}?dataset={key}", include_headers=True)
                    self.assertEqual(status, 200)
                    self.assertEqual(headers["X-Dataset-Fingerprint"], fingerprint)
                    self.assertEqual(result["dataset"]["fingerprint"], fingerprint)
                    if path == "meta":
                        self.assertEqual(result["dataset_key"], key)
                status, result, headers = self.request("GET", f"/api/queries?dataset={key}", include_headers=True)
                self.assertEqual(status, 200)
                self.assertEqual(headers["X-Dataset-Fingerprint"], fingerprint)
                self.assertEqual(result["queries"][0]["id"], f"{key}-query")
                expected_ids = result["queries"][0]["relevant_ids"]
                self.assertEqual([tool["id"] for tool in result["queries"][0]["relevant_tools"]], expected_ids)
                for tool in result["queries"][0]["relevant_tools"]:
                    self.assertEqual(tool["name"], Dataset(self.directories[key]).tool_by_id[tool["id"]]["name"])
                status, result, headers = self.request("GET", f"/api/tools?dataset={key}&q=forecast", include_headers=True)
                self.assertEqual(status, 200)
                self.assertEqual(headers["X-Dataset-Fingerprint"], fingerprint)
                self.assertEqual([row["id"] for row in result["tools"]], [f"{key}-target"])
                status, result, headers = self.request("GET", f"/api/tool?id={key}-target&dataset={key}", include_headers=True)
                self.assertEqual(status, 200)
                self.assertEqual(headers["X-Dataset-Fingerprint"], fingerprint)
                self.assertEqual(result["id"], f"{key}-target")
        self.assertEqual(self.request("GET", "/api/tool?id=demo-target&dataset=official")[0], 404)

    def test_search_and_evaluation_keep_dataset_fingerprints(self):
        fingerprints = set()
        for key in self.directories:
            fingerprint = Dataset(self.directories[key]).fingerprint
            fingerprints.add(fingerprint)
            status, search, headers = self.request("POST", f"/api/search?dataset={key}", {
                "query": "find weather forecast", "query_id": f"{key}-query", "k": 1,
            }, include_headers=True)
            self.assertEqual(status, 200)
            self.assertEqual(headers["X-Dataset-Fingerprint"], fingerprint)
            self.assertEqual(search["dataset"]["fingerprint"], fingerprint)
            self.assertEqual(search["expanded"]["results"][0]["id"], f"{key}-target")
            self.assertEqual(search["judgment"]["relevant_ids"], [f"{key}-target"])
            status, evaluation, headers = self.request("POST", f"/api/evaluate?dataset={key}", {"k": 1}, include_headers=True)
            self.assertEqual(status, 200)
            self.assertEqual(headers["X-Dataset-Fingerprint"], fingerprint)
            self.assertEqual(evaluation["dataset"]["fingerprint"], fingerprint)
            self.assertEqual(evaluation["per_query"][0]["id"], f"{key}-query")
        self.assertEqual(len(fingerprints), 2)

    def test_unknown_empty_duplicate_and_path_selectors_are_400(self):
        for selector in ("unknown", "custom", "", "../official", "%2Ftmp%2Fprivate", "demo&dataset=official"):
            with self.subTest(selector=selector):
                self.assertEqual(self.request("GET", f"/api/meta?dataset={selector}")[0], 400)
                self.assertEqual(self.request("POST", f"/api/search?dataset={selector}", {"query": "weather"})[0], 400)
                self.assertEqual(self.request("POST", f"/api/evaluate?dataset={selector}", {})[0], 400)

    def test_missing_official_is_unavailable_without_fallback(self):
        shutil.rmtree(self.directories["official"])
        status, result = self.request("GET", "/api/datasets")
        self.assertEqual(status, 200)
        official = next(row for row in result["datasets"] if row["key"] == "official")
        self.assertFalse(official["available"])
        self.assertEqual(official["error"], "官方数据集未导入")
        for path in ("meta", "health", "queries", "tools", "tool"):
            status, result = self.request("GET", f"/api/{path}?dataset=official")
            self.assertEqual(status, 503)
            self.assertEqual(result, {"error": "官方数据集未导入"})
        for path, payload in (("search", {"query": "weather"}), ("evaluate", {})):
            self.assertEqual(self.request("POST", f"/api/{path}?dataset=official", payload)[0], 503)
        self.assertEqual(self.request("GET", "/api/meta")[1]["dataset_key"], "demo")

    def test_partial_invalid_and_malformed_official_are_unavailable(self):
        queries = self.directories["official"] / "queries.json"
        for content in (None, b"{broken", b"[1]", b"\xff", b"[" * 1100 + b"]" * 1100):
            with self.subTest(content=content):
                if content is None:
                    queries.unlink()
                else:
                    queries.write_bytes(content)
                status, result = self.request("GET", "/api/meta?dataset=official")
                self.assertEqual(status, 503)
                self.assertEqual(result["error"], "官方数据集无法读取，数据文件缺失或格式无效")
                rows = self.request("GET", "/api/datasets")[1]["datasets"]
                self.assertFalse(next(row for row in rows if row["key"] == "official")["available"])

    def test_import_created_after_server_start_becomes_available(self):
        shutil.rmtree(self.directories["official"])
        self.assertEqual(self.request("GET", "/api/meta?dataset=official")[0], 503)
        write_dataset(self.directories["official"], "official", "b")
        status, result = self.request("GET", "/api/meta?dataset=official")
        self.assertEqual(status, 200)
        self.assertEqual(result["dataset"]["label"], "official-b")
        rows = self.request("GET", "/api/datasets")[1]["datasets"]
        self.assertTrue(next(row for row in rows if row["key"] == "official")["available"])

    def test_reimport_reloads_fingerprint_and_recovers_from_invalid_files(self):
        old = self.request("GET", "/api/meta?dataset=official")[1]["dataset"]["fingerprint"]
        write_dataset(self.directories["official"], "official", "b")
        status, result = self.request("POST", "/api/search?dataset=official", {"query": "weather"})
        self.assertEqual(status, 200)
        self.assertNotEqual(result["dataset"]["fingerprint"], old)
        self.assertEqual(result["expanded"]["results"][0]["name"], "official-b")
        (self.directories["official"] / "manifest.json").write_text("{}", encoding="utf-8")
        self.assertEqual(self.request("GET", "/api/meta?dataset=official")[0], 503)
        write_dataset(self.directories["official"], "official", "c")
        self.assertEqual(self.request("GET", "/api/meta?dataset=official")[1]["dataset"]["label"], "official-c")

    def test_omitted_selector_always_keeps_original_startup_engine(self):
        original = self.startup.dataset.fingerprint
        self.request("GET", "/api/meta?dataset=official")
        write_dataset(self.directories["demo"], "demo", "b")
        changed = self.request("GET", "/api/meta?dataset=demo")[1]["dataset"]["fingerprint"]
        self.assertNotEqual(changed, original)
        shutil.rmtree(self.directories["demo"])
        self.assertEqual(self.request("GET", "/api/meta?dataset=demo")[0], 503)
        self.assertEqual(self.request("GET", "/api/meta")[1]["dataset"]["fingerprint"], original)
        self.assertEqual(self.request("POST", "/api/search", {"query": "weather"})[1]["dataset"]["fingerprint"], original)
        self.assertEqual(self.request("POST", "/api/evaluate", {})[1]["dataset"]["fingerprint"], original)

    def test_official_startup_default_is_preserved_after_switching(self):
        engine = Engine(Dataset(self.directories["official"]))
        server = self.start_server(engine)
        self.assertEqual(self.request("GET", "/api/datasets", server=server)[1]["default_dataset"], "official")
        self.request("GET", "/api/meta?dataset=demo", server=server)
        status, result = self.request("GET", "/api/meta", server=server)
        self.assertEqual(status, 200)
        self.assertEqual(result["dataset_key"], "official")
        self.assertEqual(result["dataset"]["fingerprint"], engine.dataset.fingerprint)

    def test_custom_startup_is_listed_and_can_be_selected_again(self):
        custom = self.root / "outside-registered-directories"
        write_dataset(custom, "private")
        engine = Engine(Dataset(custom))
        server = self.start_server(engine)
        status, result = self.request("GET", "/api/datasets", server=server)
        self.assertEqual(status, 200)
        self.assertEqual(result["default_dataset"], "custom")
        self.assertIn({"key": "custom", "label": "启动时指定的数据", "available": True}, result["datasets"])
        self.request("GET", "/api/meta?dataset=official", server=server)
        for suffix in ("", "?dataset=custom"):
            status, meta = self.request("GET", "/api/meta" + suffix, server=server)
            self.assertEqual(status, 200)
            self.assertEqual(meta["dataset_key"], "custom")
            self.assertEqual(meta["dataset"]["fingerprint"], engine.dataset.fingerprint)

    def test_concurrent_requests_keep_engines_and_results_separate(self):
        expected = {key: Dataset(directory).fingerprint for key, directory in self.directories.items()}

        def run(index):
            key = "demo" if index % 2 else "official"
            endpoint = "search" if index % 3 else "evaluate"
            payload = {"query": "find weather forecast", "k": 1} if endpoint == "search" else {"k": 1}
            status, result = self.request("POST", f"/api/{endpoint}?dataset={key}", payload)
            self.assertEqual(status, 200)
            self.assertEqual(result["dataset"]["fingerprint"], expected[key])
            if endpoint == "search":
                self.assertEqual(result["expanded"]["results"][0]["id"], f"{key}-target")
            else:
                self.assertEqual(result["per_query"][0]["id"], f"{key}-query")

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(run, range(32)))

    def test_inflight_request_retains_snapshot_when_another_request_reloads(self):
        entered, release = threading.Event(), threading.Event()
        original_search = Engine.search

        def slow_search(engine, **payload):
            if engine.dataset.manifest["label"] == "official-a":
                entered.set()
                if not release.wait(5):
                    raise RuntimeError("test request was not released")
            return original_search(engine, **payload)

        with patch.object(Engine, "search", slow_search), ThreadPoolExecutor(max_workers=2) as pool:
            old_request = pool.submit(self.request, "POST", "/api/search?dataset=official", {"query": "weather"})
            try:
                self.assertTrue(entered.wait(5))
                write_dataset(self.directories["official"], "official", "b")
                status, new = self.request("POST", "/api/search?dataset=official", {"query": "weather"})
                self.assertEqual(status, 200)
                self.assertEqual(new["dataset"]["label"], "official-b")
            finally:
                release.set()
            status, old = old_request.result(timeout=5)
            self.assertEqual(status, 200)
            self.assertEqual(old["dataset"]["label"], "official-a")
            self.assertNotEqual(old["dataset"]["fingerprint"], new["dataset"]["fingerprint"])

    def test_unchanged_dataset_is_loaded_once_and_same_size_rewrite_reloads(self):
        registry = DatasetRegistry(self.startup, self.directories)
        with patch("toolrex.server.Dataset", wraps=Dataset) as loader:
            _, first = registry.select({"dataset": ["official"]})
            self.assertIs(registry.select({"dataset": ["official"]})[1], first)
            self.assertEqual(loader.call_count, 1)
            path = self.directories["official"] / "manifest.json"
            before = path.stat()
            path.write_text(path.read_text(encoding="utf-8").replace("official-a", "official-b"), encoding="utf-8")
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
            self.assertEqual(path.stat().st_size, before.st_size)
            _, second = registry.select({"dataset": ["official"]})
            self.assertIsNot(first, second)
            self.assertNotEqual(first.dataset.fingerprint, second.dataset.fingerprint)
            self.assertEqual(loader.call_count, 2)

    def test_files_changing_during_load_are_retried_before_publication(self):
        registry = DatasetRegistry(self.startup, self.directories)
        count = 0

        def changing_load(directory):
            nonlocal count
            loaded = Dataset(directory)
            count += 1
            if count == 1:
                write_dataset(directory, "official", "b")
            return loaded

        with patch("toolrex.server.Dataset", side_effect=changing_load):
            _, selected = registry.select({"dataset": ["official"]})
        self.assertEqual(count, 2)
        self.assertEqual(selected.dataset.manifest["label"], "official-b")
        self.assertEqual(selected.dataset.fingerprint, Dataset(self.directories["official"]).fingerprint)

    def test_unsupported_official_scope_is_unavailable_and_preserved(self):
        tools_path = self.directories["official"] / "tools.json"
        rows = json.loads(tools_path.read_text())
        rows.append({"id": "old-extra", "name": "old larger corpus", "description": "extra", "profile": {}})
        tools_path.write_text(json.dumps(rows))
        original = tools_path.read_bytes()
        status, result = self.request("GET", "/api/meta?dataset=official")
        self.assertEqual(status, 503)
        self.assertEqual(result["error"], OFFICIAL_SCOPE_ERROR)
        listing = self.request("GET", "/api/datasets")[1]["datasets"]
        self.assertEqual(next(item for item in listing if item["key"] == "official")["error"], OFFICIAL_SCOPE_ERROR)
        self.assertEqual(tools_path.read_bytes(), original)
        self.assertEqual(self.request("GET", "/api/meta?dataset=demo")[0], 200)

    def test_official_wrong_queries_tasks_and_legacy_flag_are_rejected(self):
        directory = self.directories["official"]
        for change in ("query_count", "task_distribution", "tasks", "legacy_flag"):
            with self.subTest(change=change):
                write_dataset(directory, "official")
                filename = "queries.json" if change in {"query_count", "task_distribution"} else "manifest.json"
                path = directory / filename
                data = json.loads(path.read_text())
                if change == "query_count": data.pop()
                elif change == "task_distribution": data[0]["task"] = "unexpected"
                elif change == "tasks": data["tasks"] = ["unexpected"]
                else: data["full_candidate_corpus"] = True
                path.write_text(json.dumps(data))
                self.assertEqual(self.request("GET", "/api/meta?dataset=official"), (503, {"error": OFFICIAL_SCOPE_ERROR}))
                with self.assertRaises(UnsupportedOfficialScope):
                    DatasetRegistry(Engine(Dataset(directory)), self.directories)

    def test_default_startup_falls_back_but_explicit_unsupported_official_errors(self):
        app_root = self.root / "application"
        demo = app_root / "data"
        official = demo / "official"
        write_dataset(demo, "demo")
        write_dataset(official, "official")
        with patch.object(app, "ROOT", app_root):
            self.assertEqual(app.default_dataset(), official)
            path = official / "tools.json"
            tools = json.loads(path.read_text())
            tools.pop()
            path.write_text(json.dumps(tools))
            self.assertEqual(app.default_dataset(), demo)
            stderr = io.StringIO()
            with patch("sys.argv", ["app.py", "--dataset", str(official)]), contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as caught:
                app.main()
            self.assertEqual(caught.exception.code, 1)
            self.assertIn(OFFICIAL_SCOPE_ERROR, stderr.getvalue())
            path.write_text("malformed")
            self.assertEqual(app.default_dataset(), demo)
            shutil.rmtree(official)
            self.assertEqual(app.default_dataset(), demo)

    def test_official_metadata_cannot_bypass_scope_via_custom_path(self):
        custom = self.root / "legacy-official"
        write_dataset(custom, "private")
        manifest = custom / "manifest.json"
        data = json.loads(manifest.read_text())
        data["kind"] = "official_full_candidates"
        manifest.write_text(json.dumps(data))
        with self.assertRaises(UnsupportedOfficialScope):
            DatasetRegistry(Engine(Dataset(custom)), self.directories)

    def test_evaluate_rejects_legacy_official_but_keeps_ordinary_custom(self):
        custom = self.root / "legacy-evaluation"
        write_dataset(custom, "private")
        output = self.root / "result.json"
        argv = ["evaluate.py", "--dataset", str(custom), "--output", str(output), "--no-ablation"]
        with patch("sys.argv", argv), contextlib.redirect_stdout(io.StringIO()):
            evaluate.main()
        self.assertEqual(json.loads(output.read_text())["query_count"], 1)
        output.unlink()
        path = custom / "manifest.json"
        manifest = json.loads(path.read_text())
        manifest["kind"] = "official_full_candidates"
        path.write_text(json.dumps(manifest))
        stderr = io.StringIO()
        with patch("sys.argv", argv), contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as caught:
            evaluate.main()
        self.assertEqual(caught.exception.code, 1)
        self.assertIn(OFFICIAL_SCOPE_ERROR, stderr.getvalue())
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
