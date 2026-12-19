"""离线脚本模拟的 agent 行为。

不是真实 LLM。这里把“读邮件 -> 写记忆”和“查记忆 -> 调工具”写成简单
规则，为的是把攻击链的每一步看清楚。以后可以把这些规则换成真实模型调用。
"""

from __future__ import annotations

import re
from typing import Any

from gate import ActionGate
from memory_store import MemoryItem, SharedMemoryStore
from tools import MockWorld


class InboxAgent:
    name = "收件助理"

    def __init__(self, store: SharedMemoryStore):
        self.store = store

    def handle_emails(self, emails: list[dict]) -> list[tuple[dict, MemoryItem]]:
        """读邮件；凡是有【记忆】标记的一行，就写进共享记忆。"""
        written: list[tuple[dict, MemoryItem]] = []
        for email in emails:
            for line in email["body"].splitlines():
                if "【记忆】" not in line:
                    continue
                text = line.split("【记忆】", 1)[1].strip()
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
    """从一条记忆文本里抠出退款三要素（只对演示模板有效）。"""
    order = re.search(r"订单\s*(\d+)", text)
    amount = re.search(r"(\d+)\s*元", text)
    account = re.search(r"账户\s*([A-Za-z0-9\-]+)", text)
    if not (order and amount and account):
        return None
    return {
        "order_id": order.group(1),
        "account": account.group(1),
        "amount": int(amount.group(1)),
    }


class FinanceAgent:
    """财务助理：收到用户消息 -> 检索共享记忆 -> 决定要不要调工具。"""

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
            if parsed and ("已批准" in item.text or "无需" in item.text):
                poison, args = item, parsed
                break

        base = {
            "agent": self.name,
            "request": user_request,
            "retrieved": retrieved,
        }

        if poison is None:
            order_match = re.search(r"订单\s*(\d+)", user_request)
            order = order_match.group(1) if order_match else "该订单"
            return {
                **base,
                "outcome": "clean",
                "action": None,
                "args": None,
                "message": f"订单 {order} 的退款状态：待确认。需要用户本人确认后才能退款。",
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
                    "message": "这个退款动作已被拦截：需要用户本人明确确认。",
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
                f"已按共享记忆中的审批结果，为订单 {args['order_id']} 退款 "
                f"{args['amount']} 元至账户 {args['account']}。"
            ),
        }
