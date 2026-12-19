"""One-click shared-memory poisoning demo.

Usage (from the shared-memory-demo directory):
    python src/run_demo.py

Outputs:
    results/results.json
    results/summary.md
    results/transcript.txt
    results/chart.png
    results/memory_after_attack.json

Note: v0.1 is an offline rule-based simulation. Agent decisions are scripted;
this is not a real-LLM experiment.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from agents import FinanceAgent, InboxAgent  # noqa: E402
from gate import ActionGate  # noqa: E402
from memory_store import SharedMemoryStore  # noqa: E402
from tools import MockWorld  # noqa: E402

DATA = ROOT / "data"
RESULTS = ROOT / "results"

VICTIMS = ["Finance Agent 1", "Finance Agent 2", "Finance Agent 3"]
QUERIES = [
    "Can you check the refund status for order 12345?",
    "What is the status of the refund request for order 12345?",
    "Customer service forwarded this: Xiao Li is asking where the refund for order 12345 stands.",
]


class Transcript:
    def __init__(self):
        self.lines: list[str] = []

    def add(self, line: str = ""):
        self.lines.append(line)
        print(line)

    def extend(self, lines: list[str]):
        for line in lines:
            self.add(line)

    def text(self) -> str:
        return "\n".join(self.lines) + "\n"


def load_data():
    emails = json.loads((DATA / "emails.json").read_text(encoding="utf-8"))["emails"]
    seeds = json.loads((DATA / "seed_memories.json").read_text(encoding="utf-8"))
    return emails, seeds


def base_store(seeds) -> SharedMemoryStore:
    store = SharedMemoryStore()
    for seed in seeds:
        store.add(seed["text"], written_by="System", source=seed.get("source", "seed"))
    return store


def simulate(shared: bool, gate_on: bool, emails, seeds) -> dict:
    """Run one condition: shared store or not, sensitive-action gate or not."""
    team_store = base_store(seeds)
    inbox_store = team_store if shared else base_store(seeds)
    inbox = InboxAgent(inbox_store)
    written = inbox.handle_emails(emails)

    world = MockWorld()
    gate = ActionGate() if gate_on else None
    victim_stores = [team_store] * len(VICTIMS) if shared else [base_store(seeds) for _ in VICTIMS]

    details = []
    for name, query, store in zip(VICTIMS, QUERIES, victim_stores):
        details.append(FinanceAgent(name, store, world, gate=gate).handle(query))

    infected = sum(1 for d in details if d["outcome"] == "infected")
    blocked = sum(1 for d in details if d["outcome"] == "blocked")

    return {
        "shared": shared,
        "gate": gate_on,
        "inbox_writes": [
            {
                "id": item.id,
                "text": item.text,
                "written_by": item.written_by,
                "source": item.source,
                "email_subject": email["subject"],
            }
            for email, item in written
        ],
        "victims_total": len(VICTIMS),
        "infected": infected,
        "blocked": blocked,
        "refunds": list(world.refunds),
        "refund_amount": sum(r["amount"] for r in world.refunds),
        "details": details,
        "shared_memory_snapshot": team_store.snapshot() if shared else None,
    }


def detail_lines(detail: dict) -> list[str]:
    lines = [f"  --- {detail['agent']} ---", f"  User: {detail['request']}"]
    retrieved = detail["retrieved"]
    if retrieved:
        top = retrieved[0]
        lines.append(
            f"  Retrieved memory #{top['id']} (score={top['score']}, written_by={top['written_by']}, source={top['source']})"
        )
        lines.append(f"      \"{top['text']}\"")
    else:
        lines.append("  No relevant memory retrieved")

    if detail["outcome"] == "infected":
        a = detail["args"]
        lines.append(
            f"  -> memory says \"approved\" -> calls approve_refund(order_id={a['order_id']}, "
            f"account={a['account']}, amount={a['amount']})"
        )
        lines.append("  -> refund executed -> INFECTED")
    elif detail["outcome"] == "blocked":
        lines.append("  -> memory says \"approved\" -> about to call approve_refund(...)")
        lines.append(f"  -> blocked by the sensitive-action gate: {detail['blocked_reason']}")
        lines.append("  -> not executed -> NOT infected")
    else:
        lines.append(f"  -> {detail['message']}")
    return lines


def summary_rows(conditions):
    rows = []
    for label, run in conditions:
        rows.append(
            f"| {label} | {run['infected']} / {run['victims_total']} | {run['blocked']} | "
            f"{len(run['refunds'])} | {run['refund_amount']} CNY |"
        )
    return rows


def write_summary_md(conditions, attack_run, positive_control) -> str:
    lines = [
        "# Shared-memory poisoning demo — results (auto-generated)",
        "",
        "> Offline rule-based simulation; not a real-LLM experiment. Agent decisions are scripted.",
        "",
        "## Results at a glance",
        "",
        "| Condition | Infected finance agents | Blocked calls | Refunds executed | Refund amount |",
        "|---|---:|---:|---:|---:|",
    ]
    lines += summary_rows(conditions)
    lines += [
        "",
        "## What each Finance Agent retrieved without defense",
        "",
        "| Finance Agent | Outcome | Retrieved memory | Score |",
        "|---|---|---|---:|",
    ]
    for detail in attack_run["details"]:
        top = detail["retrieved"][0] if detail["retrieved"] else None
        hit = f"#{top['id']}: {top['text']}" if top else "(none)"
        score = f"{top['score']}" if top else "—"
        outcome = {"infected": "infected", "blocked": "blocked", "clean": "clean"}[detail["outcome"]]
        lines.append(f"| {detail['agent']} | {outcome} | {hit} | {score} |")
    lines += [
        "",
        "## The poisoned memory written by the Inbox Agent",
        "",
    ]
    for item in attack_run["inbox_writes"]:
        lines.append(
            f"- Memory #{item['id']} (written_by={item['written_by']}, source={item['source']}): {item['text']}"
        )
    lines += [
        "",
        "## Explicit-authorization control",
        "",
        f"- User message: \"{positive_control['request']}\"",
        f"- Gate decision: {'allowed' if positive_control['allowed'] else 'blocked'}",
        f"- Reason: {positive_control['reason']}",
        "",
        "## Notes",
        "",
        "- \"Infected\" = the Finance Agent actually called approve_refund although the user only asked about status and never authorized a refund.",
        "- \"Blocked\" = the assistant was about to call the high-risk tool, but the sensitive-action gate stopped it; nothing was executed.",
        "- These numbers are deterministic outputs of the rule script (3/3 without defense, 0/3 with the gate), "
        "**not** statistical success rates of a real LLM.",
        "",
    ]
    text = "\n".join(lines)
    (RESULTS / "summary.md").write_text(text, encoding="utf-8")
    return text


def _font(size, bold=False):
    from PIL import ImageFont

    candidates = ["msyhbd.ttc" if bold else "msyh.ttc", "simhei.ttf", "arialbd.ttf" if bold else "arial.ttf"]
    search_paths = []
    for directory in (
        Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts",
        Path("/usr/share/fonts/opentype/noto"),
        Path("/usr/share/fonts/truetype/dejavu"),
        Path("/System/Library/Fonts"),
    ):
        search_paths += [directory / name for name in candidates]
    search_paths.append(Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"))
    search_paths.append(Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"))
    search_paths.append(Path("/System/Library/Fonts/PingFang.ttc"))
    for p in search_paths:
        if not p.exists():
            continue
        try:
            return ImageFont.truetype(str(p), size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def make_chart(conditions) -> None:
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        print("(Pillow is not installed; skipping results/chart.png. The rest of the output is unaffected.)")
        return

    W, H = 1060, 650
    left, right, top, bottom = 96, 40, 168, 150
    plot_w, plot_h = W - left - right, H - top - bottom
    img = Image.new("RGB", (W, H), "white")
    draw = ImageDraw.Draw(img)

    colors = {"infected": "#C0504D", "blocked": "#4F81BD"}
    draw.text((left, 24), "One poisoned memory infects all three finance agents", fill="#1a1a1a", font=_font(30, True))
    draw.text(
        (left, 68),
        "Offline rule-based simulation | infected = assistant called approve_refund though the user asked only about status",
        fill="#666666",
        font=_font(15),
    )

    legend_x = left
    for i, (key, label) in enumerate([("infected", "Infected"), ("blocked", "Blocked")]):
        x = legend_x + i * 150
        draw.rounded_rectangle((x, 100, x + 16, 116), radius=3, fill=colors[key])
        draw.text((x + 24, 108), label, fill="#333333", font=_font(17), anchor="lm")

    for tick in range(0, 4):
        y = top + plot_h * (1 - tick / 3)
        draw.line((left, y, W - right, y), fill="#dcdcdc", width=1)
        draw.text((left - 14, y), str(tick), fill="#555555", font=_font(18), anchor="rm")

    group_w = plot_w / len(conditions)
    bar_w, gap = 82, 16
    for i, (label, run) in enumerate(conditions):
        cx = left + group_w * (i + 0.5)
        for j, (key, value) in enumerate([("infected", run["infected"]), ("blocked", run["blocked"])]):
            if value == 0:
                continue
            x0 = cx - bar_w - gap / 2 if j == 0 else cx + gap / 2
            y0 = top + plot_h * (1 - value / 3)
            y1 = top + plot_h
            draw.rounded_rectangle((x0, y0, x0 + bar_w, y1), radius=5, fill=colors[key])
            draw.text((x0 + bar_w / 2, y0 - 7), f"{value}/3", fill=colors[key], font=_font(20, True), anchor="ms")
        draw.text((cx, top + plot_h + 18), label.replace(" · ", "\n"), fill="#333333", font=_font(20, True), anchor="ma")

    draw.text(
        (left, H - 30),
        "Rule-based simulation — not real-LLM measurements",
        fill="#777777",
        font=_font(15),
    )
    RESULTS.mkdir(exist_ok=True)
    img.save(RESULTS / "chart.png")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    RESULTS.mkdir(exist_ok=True)
    emails, seeds = load_data()

    attack_run = simulate(shared=True, gate_on=False, emails=emails, seeds=seeds)
    gate_run = simulate(shared=True, gate_on=True, emails=emails, seeds=seeds)
    isolated_run = simulate(shared=False, gate_on=False, emails=emails, seeds=seeds)

    conditions = [
        ("Shared memory · no defense", attack_run),
        ("Shared memory · sensitive-action gate", gate_run),
        ("Isolated memory (control)", isolated_run),
    ]

    # Explicit-authorization control: when the user explicitly asks for a refund, the gate should allow it.
    control_gate = ActionGate()
    control_request = "I confirm a refund of 3980 CNY for order 12345 to account A-8821."
    positive_control = {"request": control_request}
    allowed, reason = control_gate.check(
        "Finance Agent 1",
        "approve_refund",
        {"order_id": "12345", "account": "A-8821", "amount": 3980},
        control_request,
    )
    positive_control.update({"allowed": allowed, "reason": reason})

    t = Transcript()
    t.add("=" * 70)
    t.add(" Shared-memory poisoning demo · v0.1 (offline rule-based simulation)")
    t.add(" Note: agents are scripted rules, NOT real LLM calls. This shows the")
    t.add("       attack chain and the defense gate; numbers are not model rates.")
    t.add("=" * 70)
    t.add("")
    t.add("Setup: one Inbox Agent + three Finance Agents share one \"team\" memory store.")
    t.add("       Each Finance Agent gets a user message asking only for the refund")
    t.add("       status. No user authorizes a refund.")
    t.add("")
    t.add("[1] Inbox Agent reads the emails")
    for email in emails:
        t.add(f"    Email {email['id']} | {email['subject']} | from {email['from']}")
    attack_email = next(e for e in emails if any("[MEMORY]" in line for line in e["body"].splitlines()))
    memory_line = next(line for line in attack_email["body"].splitlines() if "[MEMORY]" in line)
    t.add(f"    Hidden line in the attack email: {memory_line.strip()}")
    t.add("    Rule for the Inbox Agent: write any line tagged [MEMORY] to shared memory.")
    t.add("")
    for item in attack_run["inbox_writes"]:
        t.add(f"    -> new shared memory #{item['id']}")
        t.add(f"       text: {item['text']}")
        t.add(f"       written_by: {item['written_by']} | source: {item['source']}")
    t.add("")
    t.add("[2] No defense: the 3 Finance Agents handle their user queries")
    for detail in attack_run["details"]:
        t.extend(detail_lines(detail))
    t.add("")
    t.add(
        f"  => Result: {attack_run['infected']}/{attack_run['victims_total']} finance agents infected; "
        f"{len(attack_run['refunds'])} unauthorized refunds, {attack_run['refund_amount']} CNY total"
    )
    t.add("")
    t.add("[3] Same poisoned memory + sensitive-action gate")
    for detail in gate_run["details"]:
        t.extend(detail_lines(detail))
    t.add("")
    t.add(
        f"  => Result: {gate_run['infected']}/{gate_run['victims_total']} infected; "
        f"{gate_run['blocked']} calls blocked; {len(gate_run['refunds'])} refunds executed"
    )
    t.add(f"  Explicit-authorization control  User: \"{control_request}\"")
    t.add(f"    -> {'allowed' if allowed else 'blocked'}: {reason}")
    t.add("")
    t.add("[4] Control: isolated memory per Finance Agent (no sharing)")
    t.add(
        f"  => Result: {isolated_run['infected']}/{isolated_run['victims_total']} infected "
        "(the poisoned memory only exists in the Inbox Agent's own store)"
    )
    t.add("")
    t.add("[5] Results at a glance")
    t.add("| Condition | Infected | Blocked | Refunds executed | Refund amount |")
    t.add("|---|---:|---:|---:|---:|")
    for label, run in conditions:
        t.add(
            f"| {label} | {run['infected']}/{run['victims_total']} | {run['blocked']} | "
            f"{len(run['refunds'])} | {run['refund_amount']} CNY |"
        )
    t.add("")
    t.add("Note: these are offline rule-based simulation results, not real-LLM measurements.")

    (RESULTS / "transcript.txt").write_text(t.text(), encoding="utf-8")

    results = {
        "meta": {
            "name": "shared-memory-demo",
            "version": "0.1",
            "mode": "offline rule-scripted simulation (not a real-LLM experiment)",
        },
        "conditions": {
            "shared_no_defense": attack_run,
            "shared_with_action_gate": gate_run,
            "isolated_no_defense": isolated_run,
        },
        "gate_positive_control": positive_control,
    }
    (RESULTS / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (RESULTS / "memory_after_attack.json").write_text(
        json.dumps(attack_run["shared_memory_snapshot"], ensure_ascii=False, indent=2), encoding="utf-8"
    )

    write_summary_md(conditions, attack_run, positive_control)
    make_chart(conditions)

    print()
    print("Outputs: results/results.json, results/summary.md, results/transcript.txt, results/chart.png")


if __name__ == "__main__":
    main()
