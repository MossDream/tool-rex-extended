"""A deterministic BM25 baseline implemented with the Python standard library.

This is an independently written lexical baseline, not the dense retriever or
LLM profile generation pipeline from the Tool-REX paper. Both variants use the
same tokenizer, BM25 parameters, corpus and query; only indexed text changes.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from collections.abc import Iterable

# Chinese input is usable without downloading a tokenizer. English remains the
# native language of the official dataset; no automatic translation is implied.
TOKEN_PATTERN = re.compile(r"[a-z0-9]+(?:['’-][a-z0-9]+)*|[\u3400-\u4dbf\u4e00-\u9fff]+", re.IGNORECASE)


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for match in TOKEN_PATTERN.finditer(text.casefold()):
        token = match.group()
        if "\u3400" <= token[0] <= "\u9fff":
            # Unigrams preserve one-character terms; bigrams help phrase matches.
            tokens.extend(token)
            tokens.extend(token[i:i + 2] for i in range(len(token) - 1))
        else:
            tokens.append(token)
    return tokens


def flatten(value: object) -> str:
    """Flatten a profile field without leaking IDs, labels, or metadata."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(flatten(part) for part in value)
    if isinstance(value, dict):
        return "\n".join(f"{key}: {flatten(part)}" for key, part in value.items())
    return str(value)


def document_text(tool: dict, fields: Iterable[str] = ()) -> str:
    raw = tool.get("raw_text")
    if raw is None:
        raw = f"{tool['name']}\n{tool['description']}"
    additions = [flatten(tool.get("profile", {}).get(field, "")) for field in fields]
    return "\n".join([raw, *additions])


class BM25Index:
    """Okapi BM25; ties broken by stable tool ID, never by judgment labels."""

    def __init__(self, documents: dict[str, str], *, k1: float = 1.5, b: float = 0.75):
        if not documents:
            raise ValueError("cannot index an empty corpus")
        if k1 <= 0 or not 0 <= b <= 1:
            raise ValueError("invalid BM25 parameters")
        self.k1, self.b = k1, b
        self.ids = sorted(documents)
        self.lengths: dict[str, int] = {}
        self.postings: dict[str, list[tuple[str, int]]] = defaultdict(list)
        for tool_id in self.ids:
            counts = Counter(tokenize(documents[tool_id]))
            self.lengths[tool_id] = sum(counts.values())
            for term, count in counts.items():
                self.postings[term].append((tool_id, count))
        self.average_length = sum(self.lengths.values()) / len(self.ids) or 1.0
        self.idf = {term: math.log(1 + (len(self.ids) - len(rows) + 0.5) / (len(rows) + 0.5)) for term, rows in self.postings.items()}

    def search(self, query: str, k: int) -> list[dict]:
        terms = sorted(set(tokenize(query)))
        scores = {tool_id: 0.0 for tool_id in self.ids}
        matches: dict[str, list[str]] = defaultdict(list)
        for term in terms:
            for tool_id, tf in self.postings.get(term, []):
                denominator = tf + self.k1 * (1 - self.b + self.b * self.lengths[tool_id] / self.average_length)
                scores[tool_id] += self.idf[term] * tf * (self.k1 + 1) / denominator
                matches[tool_id].append(term)
        ranked = sorted(self.ids, key=lambda tool_id: (-scores[tool_id], tool_id))[:k]
        return [{"id": tool_id, "rank": rank, "score": scores[tool_id], "matched_terms": matches[tool_id]} for rank, tool_id in enumerate(ranked, 1)]
