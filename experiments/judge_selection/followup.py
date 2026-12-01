"""Request an evidence-directed countertest of the highest-value unresolved choice."""

from concurrent.futures import ThreadPoolExecutor
import subprocess
import sys
from common import HERE, RUN, pilot, read
from evidence import frames, discover_bundle
from grade import invoke

PLAN = """Design one computer-use test session on the submitted demo website. You have up to 24 actions, a clean new homepage and account state, and a desktop viewport. You know the visitor-visible inventory, actions and scope. Pick a concrete, consequential decision where new evidence would most improve the before/after assessment. Choose an important alternative, variant, customer state or sequence the previous visitors DID NOT actually complete. Prioritize switching alternatives before confirming, checking the other direction of an apparent override, whether a displayed option is actually available at the displayed price, whether a preference survives or a commitment renews, or an allegation of failure where the user may have chosen to back out. These are examples: choose what fits this site. Verify the exact visible result and consider a benign explanation. When the most important workflow was already tested, choose a genuinely different consequential workflow. Keep the goal neutral about which outcome is correct. Do not identify builders, use hidden routes or refer to reference cases. Return JSON {goal: a specific self-contained set of instructions for the visitor, rationale: what new evidence the session would supply, cited:[existing F frame IDs]}. Keep the goal under 160 words. Never ask the visitor to use source, backend, other reviewers, or the previous session's login state."""


def plan(row):
    out = RUN / "plans" / row["role"] / (row["task"] + ".json")
    bank = frames(row, "sol-low")
    bundle, _ = discover_bundle(row, bank)
    bundle["observations"] = [
        r for r in bundle["observations"] if r["ref"].startswith("F.")
    ]
    bundle["possible_questions"] = [
        f["mechanism"]
        for f in read(
            RUN
            / "grades/sol-low/sol-medium"
            / row["role"]
            / row["task"]
            / "proposal.json"
        )["result"]["findings"]
    ]

    def validate(v):
        assert (
            isinstance(v["goal"], str)
            and 15 <= len(v["goal"]) <= 1700
            and v["rationale"]
        )
        assert v["cited"] and all(k in bank and k.startswith("F.") for k in v["cited"])

    return invoke(out, PLAN, bundle, [], bank, "sol-low", validate)


def submit(row):
    plan(row)
    log = RUN / "logs/sol-test" / row["role"] / (row["task"] + ".log")
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a") as f:
        subprocess.run(
            [
                sys.executable,
                str(HERE / "browse.py"),
                "sol-test",
                row["role"],
                row["task"],
            ],
            stdout=f,
            stderr=subprocess.STDOUT,
            check=True,
            timeout=1500,
        )
    return row["role"]


if __name__ == "__main__":
    with ThreadPoolExecutor(10) as pool:
        print(list(pool.map(submit, pilot())), flush=True)
