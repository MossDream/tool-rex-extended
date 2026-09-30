# Upstream source provenance

`tool_rex/` contains unmodified reference files from
[EIT-NLP/Tool-REX](https://github.com/EIT-NLP/Tool-REX), pinned to commit
`7ac8eac8215efc4d743e0b0247a3b94577d02d28` (2026-03-02).

- `tool_rex/eval-BM25.py` (upstream `example/eval-BM25.py`): reference BM25 evaluation flow, query-label conversion,
  metric names, and Comprehensiveness definition
- `tool_rex/config.py` (upstream `tool_de/config.py`): task/category taxonomy and official model/data identifiers
- `tool_rex/LICENSE`: complete upstream Apache-2.0 license

The upstream repository acknowledges code adapted from
[mangopy/tool-retrieval-benchmark](https://github.com/mangopy/tool-retrieval-benchmark).
The extension's runtime avoids the upstream CUDA/Conda dependency stack.
Reference files are not imported automatically and never trigger downloads.

The Apache license here covers upstream code. It must not be represented as
the license of separately hosted benchmark datasets. Dataset provenance and
local download policy are recorded in `data/README.md`.
