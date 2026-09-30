"""Small, dependency-free terminal presentation helpers.

Formatting is deliberately separate from dataset/provenance serialization.
Only section titles use color, and redirected output always stays plain text.
"""
from __future__ import annotations

import os
import sys
import unicodedata


TITLE_ACCENT = "\033[38;5;131m"  # Muted brickred; matches the dashboard's warm accent.
RESET = "\033[0m"


def display_width(text: str) -> int:
    """Count terminal columns for plain Chinese/Latin labels, not code points."""
    return sum(
        0 if unicodedata.category(char) in {"Mn", "Me", "Cf"}
        else 2 if unicodedata.east_asian_width(char) in {"W", "F"}
        else 1
        for char in text
    )


def pad_display(text: str, width: int, *, right: bool = False) -> str:
    padding = " " * max(0, width - display_width(text))
    return padding + text if right else text + padding


def print_title(title: str, *, stream=None) -> None:
    stream = sys.stdout if stream is None else stream
    color = (
        "NO_COLOR" not in os.environ
        and os.environ.get("TERM") != "dumb"
        and getattr(stream, "isatty", lambda: False)()
    )
    print(f"{TITLE_ACCENT}{title}{RESET}" if color else title, file=stream, flush=True)


def print_rows(rows, *, stream=None) -> None:
    """Print aligned label/value rows using Chinese display-column widths."""
    stream = sys.stdout if stream is None else stream
    rows = [(str(label), str(value)) for label, value in rows]
    width = max((display_width(label) for label, _ in rows), default=0)
    for label, value in rows:
        print(f"  {pad_display(label, width)}  {value}", file=stream, flush=True)


def print_summary(title: str, rows, *, stream=None) -> None:
    print_title(title, stream=stream)
    print_rows(rows, stream=stream)


def dataset_rows(summary: dict) -> list[tuple[str, object]]:
    """Unstack descriptive labels without changing the original metadata."""
    tools, queries = summary["tool_count"], summary["query_count"]
    parts = str(summary.get("label", summary.get("id", "未命名数据集"))).split(" · ")
    rows = [("数据集", parts[0])]
    for part in parts[1:]:
        # The bundled teaching label repeats counts shown on their own rows.
        if part != f"{tools} 工具 / {queries} 问题":
            rows.append(("数据范围", part))
    rows.extend([("工具数量", tools), ("查询数量", queries)])
    return rows


def print_table(headers, rows, *, right_columns=(), stream=None) -> None:
    stream = sys.stdout if stream is None else stream
    cells = [[str(value) for value in row] for row in [headers, *rows]]
    widths = [max(display_width(row[index]) for row in cells) for index in range(len(headers))]
    for row in cells:
        formatted = [pad_display(value, widths[index], right=index in right_columns) for index, value in enumerate(row)]
        print("  " + "  ".join(formatted).rstrip(), file=stream, flush=True)
