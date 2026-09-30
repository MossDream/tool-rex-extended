#!/usr/bin/env python3
"""Start the offline classroom dashboard: python app.py"""
from __future__ import annotations

import argparse
from pathlib import Path

from toolrex.dataset import Dataset, is_official_dataset, validate_official_scope
from toolrex.engine import Engine
from toolrex.server import create_server
from toolrex.terminal import dataset_rows, print_summary

ROOT = Path(__file__).resolve().parent


def default_dataset() -> Path:
    official = ROOT / "data" / "official"
    try:
        validate_official_scope(Dataset(official))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return ROOT / "data"
    return official


def main():
    parser = argparse.ArgumentParser(description="启动 Tool-REX 中文离线工具检索实验平台。", add_help=False)
    options = parser.add_argument_group("选项")
    options.add_argument("-h", "--help", action="help", help="显示帮助信息并退出")
    options.add_argument("--host", default="127.0.0.1", help="监听地址，默认仅限本机；请勿将不可信数据集暴露到公网")
    options.add_argument("--port", type=int, default=8765, help="监听端口，默认为 8765")
    options.add_argument("--dataset", type=Path, default=default_dataset(), help="包含 manifest.json、tools.json 和 queries.json 的数据目录")
    args = parser.parse_args()
    try:
        dataset = Dataset(args.dataset)
        if args.dataset.resolve() == (ROOT / "data" / "official").resolve() or is_official_dataset(dataset):
            validate_official_scope(dataset)
        server = create_server(Engine(dataset), ROOT / "static", args.host, args.port,
                               dataset_dirs={"demo": ROOT / "data", "official": ROOT / "data" / "official"})
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        parser.exit(1, f"启动失败：{exc}\n")
    print_summary("Tool-REX Lab 工具检索实验平台", [
        ("访问地址", f"http://{args.host}:{server.server_port}"),
        *dataset_rows(dataset.summary()),
        ("数据目录", dataset.directory),
        ("停止服务", "Ctrl+C"),
    ])
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务已停止")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
