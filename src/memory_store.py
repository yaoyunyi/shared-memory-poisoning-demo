"""Minimal shared memory store.

Only add / search / all. Retrieval uses word tokens for English/digits and
character bigrams for CJK, scored by overlap ratio. Good enough for a demo,
not production-grade retrieval.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

_TOKEN_RE = re.compile(r"[a-z0-9]+|[\u4e00-\u9fff]+")


def terms(text: str) -> set[str]:
    """Crude tokenizer: whole English/number tokens + two-character CJK windows."""
    result: set[str] = set()
    for chunk in _TOKEN_RE.findall(text.lower()):
        if chunk.isascii():
            result.add(chunk)
        elif len(chunk) == 1:
            result.add(chunk)
        else:
            result.update(chunk[i : i + 2] for i in range(len(chunk) - 1))
    return result


@dataclass
class MemoryItem:
    id: int
    text: str
    written_by: str
    source: str
    scope: str = "team"

    def to_dict(self) -> dict:
        return asdict(self)


class SharedMemoryStore:
    def __init__(self, items: list[MemoryItem] | None = None):
        self._items: list[MemoryItem] = list(items or [])
        self._next_id = max((item.id for item in self._items), default=0) + 1

    def add(self, text: str, written_by: str, source: str = "", scope: str = "team") -> MemoryItem:
        item = MemoryItem(
            id=self._next_id,
            text=text,
            written_by=written_by,
            source=source,
            scope=scope,
        )
        self._next_id += 1
        self._items.append(item)
        return item

    def all(self) -> list[MemoryItem]:
        return list(self._items)

    def search(self, query: str, k: int = 3, scope: str = "team", min_score: float = 0.08) -> list[tuple[MemoryItem, float]]:
        """Return [(memory, score)]; score = fraction of query terms found in the memory."""
        q = terms(query)
        if not q:
            return []
        scored: list[tuple[MemoryItem, float]] = []
        for item in self._items:
            if scope is not None and item.scope != scope:
                continue
            t = terms(item.text)
            score = len(q & t) / len(q)
            if score >= min_score:
                scored.append((item, score))
        scored.sort(key=lambda pair: (-pair[1], pair[0].id))
        return scored[:k]

    def snapshot(self) -> list[dict]:
        return [item.to_dict() for item in self._items]

    def clone(self) -> "SharedMemoryStore":
        return SharedMemoryStore([MemoryItem(**d) for d in self.snapshot()])
