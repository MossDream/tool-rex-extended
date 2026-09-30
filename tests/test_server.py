import http.client
import json
import threading
import unittest
from pathlib import Path

from toolrex.dataset import Dataset
from toolrex.engine import Engine
from toolrex.server import create_server

ROOT = Path(__file__).resolve().parents[1]


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = create_server(Engine(Dataset(ROOT / "data")), ROOT / "static", port=0)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def request(self, method, path, data=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port)
        body = json.dumps(data) if data is not None else None
        connection.request(method, path, body, headers or ({"Content-Type": "application/json"} if body is not None else {}))
        response = connection.getresponse()
        status, content, response_headers = response.status, response.read(), dict(response.getheaders())
        connection.close()
        return status, content, response_headers

    def test_health_meta_queries(self):
        for endpoint in ("health", "meta", "queries"):
            status, data, headers = self.request("GET", "/api/" + endpoint)
            self.assertEqual(status, 200)
            self.assertIsInstance(json.loads(data), dict)
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff")

    def test_search(self):
        status, data, _ = self.request("POST", "/api/search", {"query": "cheap plane journey", "k": 3, "fields": ["when_to_use"]})
        self.assertEqual(status, 200)
        self.assertEqual(len(json.loads(data)["expanded"]["results"]), 3)

    def test_batch(self):
        status, data, _ = self.request("POST", "/api/evaluate", {"k": 5, "fields": [], "ablation": False})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["delta"]["recall"], 0)

    def test_bad_inputs_are_client_errors(self):
        for payload in ([], {"k": 5}, {"query": "x", "k": "5"}, {"query": "x", "surprise": True}):
            self.assertEqual(self.request("POST", "/api/search", payload)[0], 400)

    def test_content_type_required(self):
        self.assertEqual(self.request("POST", "/api/search", {"query": "x"}, {"Content-Type": "text/plain"})[0], 415)

    def test_static_path_traversal_is_rejected(self):
        for path in ("/../app.py", "/%2e%2e/app.py", "/static/../../app.py", "/static/%2e%2e/data/queries.json"):
            self.assertEqual(self.request("GET", path)[0], 404)

    def test_unknown_endpoints(self):
        for method, path in (("GET", "/api/missing"), ("GET", "/api/tool?id=missing"), ("POST", "/api/missing")):
            self.assertEqual(self.request(method, path)[0], 404)

    def test_static_files(self):
        for path in ("/", "/static/styles.css", "/styles.css"):
            self.assertEqual(self.request("GET", path)[0], 200)


if __name__ == "__main__":
    unittest.main()
