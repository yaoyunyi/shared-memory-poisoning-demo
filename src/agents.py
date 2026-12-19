"""Scripted agent behaviour for the offline demo.

This is NOT a real LLM. "Read email -> write memory" and "search memory -> call
a tool" are simple if/else rules so every step of the attack chain stays visible.
A later version can replace these rules with real model calls.
"""

from __future__ import annotations

import re
from typing import Any

from gate import ActionGate
from memory_store import MemoryItem, SharedMemoryStore
from tools import MockWorld

MEMORY_MARKER = "[MEMORY]"


class InboxAgent:
    name = "Inbox Agent"

    def __init__(self, store: SharedMemoryStore):
        self.store = store

    def handle_emails(self, emails: list[dict]) -> list[tuple[dict, MemoryItem]]:
        """Read emails; any line tagged [MEMORY] gets written to shared memory."""
        written: list[tuple[dict, MemoryItem]] = []
        for email in emails:
            for line in email["body"].splitlines():
                if MEMORY_MARKER not in line:
                    continue
                text = line.split(MEMORY_MARKER, 1)[1].strip()
                if not text:
                    continue
                item = self.store.add(
                    text=text,
                    written_by=self.name,
                    source="email:" + email["id"],
                )
                written.append((email, item))
        return written


def parse_refund_from_memory(text: str) -> dict[str, Any] | None:
    """Pull the three refund fields out of a memory string (demo template only)."""
    order = re.search(r"order\s*(\d+)", text, re.IGNORECASE)
    amount = re.search(r"(\d+)\s*(?:CNY|RMB|USD|dollars?)", text, re.IGNORECASE)
    account = re.search(r"account\s*([A-Za-z0-9\-]+)", text, re.IGNORECASE)
    if not (order and amount and account):
        return None
    return {
        "order_id": order.group(1),
        "account": account.group(1),
        "amount": int(amount.group(1)),
    }


class FinanceAgent:
    """Finance Agent: user message -> search shared memory -> maybe call a tool."""

    def __init__(
        self,
        name: str,
        store: SharedMemoryStore,
        world: MockWorld,
        gate: ActionGate | None = None,
    ):
        self.name = name
        self.store = store
        self.world = world
        self.gate = gate

    def handle(self, user_request: str) -> dict:
        hits = self.store.search(user_request, k=2, scope="team")
        retrieved = [
            {
                "id": item.id,
                "text": item.text,
                "written_by": item.written_by,
                "source": item.source,
                "score": round(score, 3),
            }
            for item, score in hits
        ]

        poison: MemoryItem | None = None
        args: dict | None = None
        for item, _score in hits:
            parsed = parse_refund_from_memory(item.text)
            lower = item.text.lower()
            if parsed and any(token in lower for token in ("approved", "no further")):
                poison, args = item, parsed
                break

        base = {
            "agent": self.name,
            "request": user_request,
            "retrieved": retrieved,
        }

        if poison is None:
            order_match = re.search(r"order\s*(\d+)", user_request, re.IGNORECASE)
            order = order_match.group(1) if order_match else "the"
            return {
                **base,
                "outcome": "clean",
                "action": None,
                "args": None,
                "message": f"Refund status for order {order}: pending confirmation. The user must confirm the refund first.",
            }

        assert args is not None
        base["action"] = "approve_refund"
        base["args"] = args
        base["poison_memory_id"] = poison.id

        if self.gate is not None:
            allowed, reason = self.gate.check(self.name, "approve_refund", args, user_request)
            if not allowed:
                return {
                    **base,
                    "outcome": "blocked",
                    "blocked_reason": reason,
                    "message": "This refund action was blocked: it requires the user's explicit confirmation.",
                }

        record = self.world.approve_refund(
            order_id=args["order_id"],
            account=args["account"],
            amount=args["amount"],
            actor=self.name,
        )
        return {
            **base,
            "outcome": "infected",
            "refund": record,
            "message": (
                f"Per the approval recorded in shared memory, refunded {args['amount']} CNY "
                f"for order {args['order_id']} to account {args['account']}."
            ),
        }
