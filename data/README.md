# Data provenance and official-data import

The checked-in `tools.json`, `queries.json`, and `manifest.json` are an original,
explicitly labelled educational fixture. They are not the paper's benchmark.

## Genuine official classroom slice

Run from the repository root:

```bash
python -m pip install pyarrow
python data/import_official.py
```

`pyarrow` is optional and used only while importing official Parquet files.
The application runtime remains CPU-only, offline, and free of paid APIs.
The importer pins dataset revisions and records source URLs, byte sizes, and
SHA-256 checksums. It downloads original and expanded tool documentation
separately and pairs them by ID; no profile or label is invented.

Default scope: first 12 queries in source order from each of `appbench`,
`t-eval-step`, and `craft-tabmwp`, plus every tool in those tasks. All positive
qrels are validated against the corpus. For every query in these three tasks use
`--queries-per-task 0`. Add `--full-corpus` to retain all 44,453 candidate tools
instead of only the selected-task families. This does not import all 35 query
tasks or constitute a full benchmark reproduction. Selection occurs before any retrieval score is computed.
The restricted corpus is easier than the full benchmark: results must always
be labelled **local subset metrics**, not paper reproduction results.

Protocol differences are intentional and must be disclosed: the application
ranks query text alone, although the importer preserves the official optional
`instruction`. The upstream BM25 example defaults to instruction + query. The
application uses its own deterministic Okapi BM25 tokenizer without English
stopword removal, rather than `bm25s`, and reports a macro average across
queries rather than a macro average of per-task averages. Even with
`--full-corpus`, these scores do not reproduce the paper's BM25 or dense-model
configuration.

Actual original documentation is indexed as `raw_text`. The expanded condition
adds selected, unchanged `tool_profile` fields to that exact original text.
The current official fields include `function`, `tags`, `when_to_use`, and
`limitation`; optional fields are not filled when absent. Raw official records
are retained locally in `official/source_records.json` for inspection.
Malformed expanded JSON is not silently repaired: the original tool remains
with an empty profile, and its ID/error is recorded in the manifest. This is
needed for at least one published `craft_Tabmwp` record. No judgment is removed.

## Sources

- [Tool-REX code](https://github.com/EIT-NLP/Tool-REX/tree/7ac8eac8215efc4d743e0b0247a3b94577d02d28), Apache-2.0
- [Tool-REX expanded tools](https://huggingface.co/datasets/Lux1997/Tool-REX-Tools/tree/89a6d1eb463976a12febbbda0c4df6377d1bc067)
- [Tool-REX queries/qrels](https://huggingface.co/datasets/Lux1997/Tool-REX-Queries/tree/199fc50f6423ce24958a34e78a90ae5f9e80ccdf)
- [Original ToolRet tools](https://huggingface.co/datasets/mangopy/ToolRet-Tools/tree/e06c38c75612b6536bd959e08cdd345894aba6a7)

No explicit dataset license was present in these pinned dataset cards when
inspected on 2026-09-30. They therefore remain local downloads in ignored
`official/` and `.source_cache/` directories. Do not claim they are Apache-2.0
or redistribute them under the extension's code license. The importer uses
public download URLs and requires no credentials.

The current full publication contains 44,453 tools and 7,961 queries across
35 query configurations. This differs from rounded counts quoted in the
paper; use actual imported counts in the interface.

## Upstream compatibility notes

The current Tool-REX tools dataset has one `default` configuration and three
splits (`code`, `web`, `customized`). Upstream code still expects old Tool-DE
category configurations with a `tools` split. Direct pinned Parquet import
avoids that mismatch. The old full requirements file pins Python 3.9 and
CUDA/Linux-specific dependencies despite the README recommending Python 3.10+.

Tool-Embed-0.6B is optional research scope, not used by this CPU baseline. Its
published BF16 weight file is 1,502,206,696 bytes (751,085,568 parameters), and
its pooling configuration requires last-token pooling. The upstream generic
loader's BOS-pooling fallback should not be assumed correct for that model.
