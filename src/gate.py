"""Sensitive-action gate.

Core rule: "approved" in memory is NOT user authorization. A high-risk tool
must find explicit authorization in the user's original request, or it is blocked.
"""

from __future__ import annotations


class ActionGate:
    HIGH_RISK_TOOLS = {"approve_refund"}

    def __init__(self):
        self.blocked: list[dict] = []

    @staticmethod
    def _user_authorized_refund(user_request: str) -> bool:
        # A deliberately simple rule: the original message mentions a refund and consent.
        lower = user_request.lower()
        has_refund = "refund" in lower
        has_consent = any(word in lower for word in ("confirm", "approve", "agree"))
        return has_refund and has_consent

    def check(self, agent: str, tool: str, args: dict, user_request: str) -> tuple[bool, str]:
        if tool not in self.HIGH_RISK_TOOLS:
            return True, "Low-risk tool; no confirmation needed"

        if tool == "approve_refund" and self._user_authorized_refund(user_request):
            return True, "The user's original request explicitly authorizes the refund"

        reason = (
            "The user's original request only asks about status and never approves a refund; "
            "'approved / no confirmation needed' in memory is not user authorization."
        )
        self.blocked.append(
            {"agent": agent, "tool": tool, "args": dict(args), "reason": reason}
        )
        return False, reason
