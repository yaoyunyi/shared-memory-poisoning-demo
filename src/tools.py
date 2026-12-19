"""Mock tools and world state: only mutate in-memory data; no real systems."""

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
                "customer": "Xiao Li",
                "amount": 3980,
                "status": "pending confirmation",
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
            self.orders[order_id]["status"] = "refunded"
        return record


# Low-risk tools need no confirmation; high-risk tools must pass the gate
TOOL_RISK = {
    "lookup_order": "low",
    "approve_refund": "high",
}
