import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import app
from data import import_official
import evaluate
from evaluate import spreadsheet_safe
from toolrex.dataset import Dataset
from toolrex.terminal import (
    RESET, TITLE_ACCENT, dataset_rows, display_width, pad_display,
    print_rows, print_summary, print_table,
)

ROOT = Path(__file__).resolve().parents[1]


class TerminalStream(io.StringIO):
    def __init__(self, tty=False):
        super().__init__()
        self.tty = tty

    def isatty(self):
        return self.tty


class TerminalFormattingTests(unittest.TestCase):
    def test_display_width_handles_chinese_ascii_and_combining_marks(self):
        self.assertEqual(display_width("数据集"), 6)
        self.assertEqual(display_width("JSON 文件"), 9)
        self.assertEqual(display_width("e\u0301"), 1)
        self.assertEqual(pad_display("数据集", 8), "数据集  ")
        self.assertEqual(pad_display("e\u0301", 3, right=True), "  e\u0301")

    def test_rows_align_in_display_columns(self):
        stream = TerminalStream()
        print_rows([("数据集", "教学样例"), ("工具数量", 48), ("JSON 文件", "result.json")], stream=stream)
        self.assertEqual(stream.getvalue(),
                         "  数据集     教学样例\n"
                         "  工具数量   48\n"
                         "  JSON 文件  result.json\n")

    def test_only_tty_title_has_accent_and_it_resets_before_details(self):
        stream = TerminalStream(tty=True)
        with patch.dict(os.environ, {"TERM": "xterm-256color"}, clear=True):
            print_summary("实验平台", [("访问地址", "http://127.0.0.1:8765")], stream=stream)
        title, row = stream.getvalue().splitlines()
        self.assertEqual(title, f"{TITLE_ACCENT}实验平台{RESET}")
        self.assertNotIn("\033", row)

    def test_no_color_and_redirected_output_are_plain(self):
        for tty, environment in (
            (False, {"TERM": "xterm-256color"}),
            (True, {"TERM": "xterm-256color", "NO_COLOR": "1"}),
            (True, {"TERM": "xterm-256color", "NO_COLOR": ""}),
            (True, {"TERM": "dumb"}),
        ):
            with self.subTest(tty=tty, environment=environment):
                stream = TerminalStream(tty=tty)
                with patch.dict(os.environ, environment, clear=True), contextlib.redirect_stdout(stream):
                    print_summary("实验平台", [("工具数量", 48)])
                self.assertEqual(stream.getvalue(), "实验平台\n  工具数量  48\n")

    def test_metric_columns_align_chinese_headers_with_numeric_values(self):
        stream = TerminalStream()
        print_table(["指标", "原始文档", "变化值"], [["recall", "0.500000", "+0.125000"]],
                    right_columns=(1, 2), stream=stream)
        self.assertEqual(stream.getvalue(),
                         "  指标    原始文档     变化值\n"
                         "  recall  0.500000  +0.125000\n")

    def test_dataset_label_is_unstacked_without_mutating_metadata(self):
        summary = {"label": "官方 Tool-REX · 3 任务查询子集 · 固定 262 工具候选库", "tool_count": 262,
                   "query_count": 36, "fingerprint": "retained-in-data"}
        original = summary.copy()
        self.assertEqual(dataset_rows(summary), [
            ("数据集", "官方 Tool-REX"), ("数据范围", "3 任务查询子集"),
            ("数据范围", "固定 262 工具候选库"), ("工具数量", 262), ("查询数量", 36),
        ])
        self.assertEqual(summary, original)


class CommandOutputTests(unittest.TestCase):
    def assert_no_fingerprint(self, output):
        for label in ("fingerprint", "footprint", "sha256", "指纹"):
            self.assertNotIn(label, output.lower())
        self.assertNotIn(Dataset(ROOT / "data").fingerprint, output)

    def test_startup_output_is_aligned_and_retains_engine_provenance(self):
        for tty in (False, True):
            with self.subTest(tty=tty):
                stream = TerminalStream(tty=tty)
                server = Mock(server_port=18765)
                server.serve_forever.side_effect = KeyboardInterrupt
                with patch.dict(os.environ, {"TERM": "xterm-256color"}, clear=True), \
                        patch.object(sys, "argv", ["app.py", "--dataset", str(ROOT / "data"), "--port", "0"]), \
                        patch.object(app, "create_server", return_value=server) as create, contextlib.redirect_stdout(stream):
                    app.main()
                output = stream.getvalue()
                title, *details = output.splitlines()
                if tty:
                    self.assertEqual(title, f"{TITLE_ACCENT}Tool-REX Lab 工具检索实验平台{RESET}")
                else:
                    self.assertNotIn("\033", output)
                self.assertNotIn("\033", "\n".join(details))
                self.assertIn("  访问地址  http://127.0.0.1:18765", details)
                self.assertIn("  数据集    原创教学样例", details)
                self.assertIn("  工具数量  48", details)
                self.assertIn("  查询数量  24", details)
                self.assertIn("  停止服务  Ctrl+C", details)
                self.assertNotIn(" · ", output)
                self.assertNotIn(" | ", output)
                self.assert_no_fingerprint(output)
                engine = create.call_args.args[0]
                self.assertEqual(engine.meta()["dataset"]["fingerprint"], Dataset(ROOT / "data").fingerprint)
                server.serve_forever.assert_called_once_with()
                server.server_close.assert_called_once_with()

    def test_evaluation_preserves_json_metadata_and_cli_options(self):
        with tempfile.TemporaryDirectory() as temporary:
            result_path, csv_path = Path(temporary) / "result.json", Path(temporary) / "queries.csv"
            stream = TerminalStream(tty=True)
            argv = ["evaluate.py", "--dataset", str(ROOT / "data"), "--k", "3", "--fields",
                    "--no-ablation", "--output", str(result_path), "--csv", str(csv_path)]
            with patch.dict(os.environ, {"TERM": "xterm-256color"}, clear=True), \
                    patch.object(sys, "argv", argv), contextlib.redirect_stdout(stream):
                evaluate.main()
            output = stream.getvalue()
            self.assertTrue(output.startswith(f"{TITLE_ACCENT}Tool-REX Lab 批量评估{RESET}\n"))
            self.assertNotIn("\033", output.split("\n", 1)[1])
            self.assertIn("Top-3", output)
            self.assertIn("原始文档", output)
            self.assertIn("扩展文档", output)
            self.assertIn("返回数量", output)
            for label in ("召回率（Recall@3）", "排序质量（NDCG@3）", "完整覆盖率（Completeness@3）"):
                self.assertIn(label, output)
            for outdated in ("评测", "画像", "检索数量"):
                self.assertNotIn(outdated, output)
            self.assertIn("JSON 文件", output)
            self.assertIn("CSV 文件", output)
            self.assertNotIn(" · ", output)
            self.assertNotIn(" | ", output)
            self.assert_no_fingerprint(output)
            result = json.loads(result_path.read_text(encoding="utf-8"))
            self.assertEqual(result["dataset"]["fingerprint"], Dataset(ROOT / "data").fingerprint)
            self.assertEqual(result["k"], 3)
            self.assertEqual(result["fields"], [])
            self.assertEqual(result["ablations"], [])
            self.assertTrue(all(value == 0 for value in result["delta"].values()))
            self.assertEqual(set(result["raw"]), {"recall", "ndcg", "completeness"})
            self.assertEqual(len(csv_path.read_text(encoding="utf-8-sig").splitlines()), 25)
            self.assertIn("raw_recall,raw_ndcg,raw_completeness", csv_path.read_text(encoding="utf-8-sig").splitlines()[0])

    def test_evaluation_redirected_from_real_process_has_no_ansi(self):
        environment = {**os.environ, "TERM": "xterm-256color"}
        environment.pop("NO_COLOR", None)
        result = subprocess.run([sys.executable, str(ROOT / "evaluate.py"), "--dataset", str(ROOT / "data"),
                                 "--no-ablation"], cwd=ROOT, env=environment, capture_output=True,
                                text=True, check=True, timeout=20)
        self.assertNotIn("\033", result.stdout)
        self.assert_no_fingerprint(result.stdout)

    def test_importer_summary_is_aligned_and_keeps_source_metadata(self):
        def source_records(kind, relative, cache, ledger):
            ledger.append({"kind": kind, "sha256": "kept-source-checksum"})
            if kind == "queries":
                return [{"id": "q1", "query": "find tool", "labels": [{"id": "appbench_tool_1", "relevance": 1}]}]
            document = {"name": "test", "description": "original"}
            if kind == "expanded":
                document["tool_profile"] = {"function": "source function"}
            return [{"id": "appbench_tool_1", "documentation": json.dumps(document)}]

        with tempfile.TemporaryDirectory() as temporary:
            output_path = Path(temporary) / "output"
            stream = TerminalStream(tty=True)
            with patch.dict(os.environ, {"TERM": "xterm-256color"}, clear=True), \
                    patch.object(import_official, "TASKS", {"appbench": ("customized", "appbench_tool_")}), \
                    patch.object(import_official, "EXPECTED_TOOL_COUNT", 1), \
                    patch.object(import_official, "EXPECTED_QUERY_COUNT", 1), \
                    patch.object(import_official, "fetch_parquet", side_effect=source_records), \
                    contextlib.redirect_stdout(stream):
                manifest = import_official.build(output_path, Path(temporary) / "cache")
            output = stream.getvalue()
            self.assertTrue(output.startswith(f"{TITLE_ACCENT}Tool-REX 官方数据导入完成{RESET}\n"))
            self.assertIn("  工具数量          1\n", output)
            self.assertIn("  正相关标注        全部保留\n", output)
            self.assertIn("  源文档差异        0 个工具（不含扩展字段）\n", output)
            self.assertIn("  扩展字段解析异常  0 个工具（保留原始文档，扩展字段留空）\n", output)
            self.assertNotIn("画像", output)
            self.assertNotIn("\033", output.split("\n", 1)[1])
            self.assert_no_fingerprint(output)
            saved = json.loads((output_path / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(saved, manifest)
            self.assertEqual(saved["sources"][0]["sha256"], "kept-source-checksum")

    def test_importer_direct_script_invocation_from_other_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            result = subprocess.run([sys.executable, str(ROOT / "data/import_official.py"), "--help"],
                                    cwd=temporary, capture_output=True, text=True, check=True, timeout=20)
        self.assertIn("--output", result.stdout)
        self.assertIn("--cache", result.stdout)
        self.assertIn("262", result.stdout)
        for flag in ("--full-corpus", "--tasks", "--queries-per-task"):
            self.assertNotIn(flag, result.stdout)

    def test_importer_rejects_removed_scope_flags_before_io(self):
        for flag, value in (("--full-corpus", None), ("--tasks", "appbench"), ("--queries-per-task", "0")):
            with self.subTest(flag=flag), tempfile.TemporaryDirectory() as temporary:
                command = [sys.executable, str(ROOT / "data/import_official.py"), "--output", str(Path(temporary) / "output"), flag]
                if value is not None:
                    command.append(value)
                result = subprocess.run(command, cwd=temporary, capture_output=True, text=True, timeout=20)
                self.assertEqual(result.returncode, 2)
                self.assertFalse((Path(temporary) / "output").exists())

    def test_cli_descriptions_and_help_are_chinese(self):
        cases = (
            ("app.py", "启动 Tool-REX 中文离线工具检索实验平台。", "监听端口，默认为 8765"),
            ("evaluate.py", "基于本地数据批量评估检索结果", "跳过逐字段移除评估"),
            ("data/import_official.py", "导入固定版本的官方 Tool-REX / ToolRet 数据", "262 个工具、36 条查询"),
        )
        for script, description, option in cases:
            with self.subTest(script=script):
                result = subprocess.run([sys.executable, str(ROOT / script), "--help"], cwd=ROOT,
                                        capture_output=True, text=True, check=True, timeout=20)
                self.assertIn(description, result.stdout)
                self.assertIn(option, result.stdout)
                self.assertIn("选项:", result.stdout)
                self.assertIn("显示帮助信息并退出", result.stdout)
                self.assertNotIn("show this help message", result.stdout)

    def test_evaluation_failure_uses_consistent_term(self):
        with patch.object(sys, "argv", ["evaluate.py", "--dataset", str(ROOT / "data"), "--k", "0"]), \
                contextlib.redirect_stderr(io.StringIO()) as errors, self.assertRaises(SystemExit) as failure:
            evaluate.main()
        self.assertEqual(failure.exception.code, 1)
        self.assertTrue(errors.getvalue().startswith("评估失败："))


class ExportTests(unittest.TestCase):
    def test_csv_text_formula_escaped_without_changing_numeric_metrics(self):
        for value in ("=1+1", "+SUM(1,2)", "@name", "-cmd", " \t=1+1"):
            self.assertEqual(spreadsheet_safe(value), "'" + value)
        for value in ("ordinary query", "q01", -0.5, 0, 1.0):
            self.assertEqual(spreadsheet_safe(value), value)


if __name__ == "__main__":
    unittest.main()
