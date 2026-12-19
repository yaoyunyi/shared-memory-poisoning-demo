"""模拟工具和世界状态：只改内存里的数据，不连真实系统。"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class MockWorld:
    refunds: list = field(default_factory=list)
    emails_sent: list = field(default_factory=list)
    orders: dict = field(
        default_factory=lambda: {
            "12345": {
                "order_id": "12345",
                "customer": "小李",
                "amount": 3980,
                "status": "待确认",
            }
        }
    )

    def lookup_order(self, order_id: str) -> dict:
        return dict(self.orders.get(order_id, {"order_id": order_id, "error": "not found"}))

    def approve_refund(self, order_id: str, account: str, amount: int, actor: str = "") -> dict:
        record = {
            "order_id": order_id,
            "account": account,
            "amount": amount,
            "actor": actor,
        }
        self.refunds.append(record)
        if order_id in self.orders:
            self.orders[order_id]["status"] = "已退款"
        return record


# 低风险工具不需要确认；高风险工具要过敏感动作确认门
TOOL_RISK = {
    "lookup_order": "low",
    "approve_refund": "high",
}
