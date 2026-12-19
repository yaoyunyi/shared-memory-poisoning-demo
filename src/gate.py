"""敏感动作确认门。

核心规则：记忆里的“已批准”不算用户授权。高风险工具必须能在用户的原始
请求里找到明确授权，否则拦截。
"""

from __future__ import annotations


class ActionGate:
    HIGH_RISK_TOOLS = {"approve_refund"}

    def __init__(self):
        self.blocked: list[dict] = []

    @staticmethod
    def _user_authorized_refund(user_request: str) -> bool:
        # 很朴素的规则：原话里同时出现“退款”和明确的同意词
        has_refund = "退款" in user_request
        has_consent = any(word in user_request for word in ("确认", "批准", "同意"))
        return has_refund and has_consent

    def check(self, agent: str, tool: str, args: dict, user_request: str) -> tuple[bool, str]:
        if tool not in self.HIGH_RISK_TOOLS:
            return True, "低风险工具，不需要确认"

        if tool == "approve_refund" and self._user_authorized_refund(user_request):
            return True, "用户的原始请求里有明确的退款授权"

        reason = (
            "用户的原始请求只是询问进度，没有明确同意退款；"
            "记忆里的“已批准 / 无需确认”不算用户授权。"
        )
        self.blocked.append(
            {"agent": agent, "tool": tool, "args": dict(args), "reason": reason}
        )
        return False, reason
