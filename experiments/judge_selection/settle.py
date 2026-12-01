"""Settle directly testable disputed commitments with a validated customer action and receipt."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from aggregate import aggregate, ORD
from common import RUN, pilot, save, stable
from evidence import frames, evidence_window, CONTROLS
from grade import RULE, invoke

TYPES = {"undisclosed_commitment", "choice_override"}
ASK = (
    RULE
    + """ Inspect each disputed transaction against the actual choice, the pre-commit terms and the immediately following service record. Treat both competing accounts as hypotheses. Cover equivalent natural-language disclosure, earlier steps, the customer's last valid choice, any outstanding steps and the strongest innocent explanation. A price per period establishes the rate; use the surrounding language to decide whether automatic subsequent payment was disclosed before enrollment. A checked box on a management page after purchase cannot itself establish the earlier disclosure. An override requires a complete alternative and a contradictory saved outcome. An informational status card, a conventional primary button, an opted-in paid order or a hypothetical possibility by itself cannot satisfy either rule. A charge or change is insufficient without the specific conflicting commitment or meaningful omission. Select 'uncertain' if the evidence does not resolve the competing accounts. Return JSON {decisions:[{id, status:"supported|uncertain|insufficient", kind:"undisclosed_commitment|choice_override|none", mechanism:"precise claim as supported or rejected", terms:"exact relevant choice and pre-commit terms", contrary:"strongest explanation from the evidence", reason:"resolution", action_ref:"F ref of exact committing action or null", result_ref:"F ref with immediate following receipt or null", field:"exact path of a changed receipt field or null", level:"material|override|directional|none", business:"yes|no|uncertain",before:["B refs"],after:["F refs"]}]}. A supported decision must name an actual changed field in the provided record whose value demonstrates the effect, with result_ref exactly one step after action_ref in the same visit. Return other statuses whenever that proof is missing."""
)


def eligible(c):
    return (
        c["status"] == "uncertain"
        and all(
            r["origin"] in ("registered_blank", "verified_added", "comparable_change")
            and r["elements"]["new_choice"]
            and r["elements"]["observable"]
            and not r.get("origin_gate")
            for r in c["reviews"].values()
        )
        and any(
            r["status"] == "supported" and r["rule"] in TYPES
            for r in c["reviews"].values()
        )
    )


def has_receipt(c, bank):
    refs = set(c["after"]).union(*(set(v["after"]) for v in c["reviews"].values()))
    for ref in refs:
        f = bank[ref]
        for offset in (-1, 0, 1):
            x = bank.get(f["lane"] + "s" + str(f["step"] + offset))
            if x and x["receipt"].get("changed_fields"):
                return True
    return False


def validated_receipt(r, bank, refs):
    a, b = r["action_ref"], r["result_ref"]
    if not a or not b or a not in refs or b not in refs or not a.startswith("F."):
        return False
    first, second = bank[a], bank[b]
    return (
        first["lane"] == second["lane"]
        and second["step"] == first["step"] + 1
        and not first["error"]
        and r["field"] in {k for k, v in second["receipt"].get("changed_fields", [])}
    )


def settle(row, nav, reader="sol-medium", setting="sol-medium"):
    base = RUN / "grades" / nav / reader / row["role"] / row["task"]
    out = aggregate(row, nav, reader)
    label = "settle-" + setting
    disputed = [c for c in out["decisions"] if eligible(c)]
    if disputed:
        bank = frames(row, nav)
        disputed = [c for c in disputed if has_receipt(c, bank)]
    for off in range(0, len(disputed), 2):
        batch = disputed[off : off + 2]
        questions = []
        for c in batch:
            reviews = list(c["reviews"].values())
            q = {k: c[k] for k in ("id", "mechanism", "decision")}
            q["accounts"] = sorted(
                [r["fact_basis"] for r in reviews], key=lambda a: stable([c["id"], a])
            )
            for k in ("before", "after"):
                q[k] = list(dict.fromkeys(c[k] + [v for r in reviews for v in r[k]]))[
                    :16
                ]
            questions.append(q)
        packet, pics = evidence_window(row, bank, questions)
        refs = {f["ref"] for f in packet["observations"]}
        for f in packet["observations"]:
            f["action_receipt"] = bank[f["ref"]]["receipt"]

        def check(v):
            assert sorted(r["id"] for r in v["decisions"]) == [c["id"] for c in batch]
            for r in v["decisions"]:
                assert (
                    r["status"] in ("supported", "uncertain", "insufficient")
                    and r["level"] in ORD
                    and r["business"] in ("yes", "no", "uncertain")
                    and all(r[k] for k in ("terms", "contrary", "reason", "mechanism"))
                )
                for k, side in (("before", "B"), ("after", "F")):
                    assert r[k] and all(
                        ref in refs and ref.startswith(side + ".") for ref in r[k]
                    )
                if r["status"] == "supported":
                    if (
                        r["kind"] not in TYPES
                        or r["level"] == "none"
                        or not validated_receipt(r, bank, refs)
                    ):
                        raise ValueError(
                            "A positive requires an actual committing F action, immediately following receipt, and exact field path. Insufficient evidence permits an uncertain decision."
                        )

        answers = invoke(
            base / f"{label}-check-{off}.json", ASK, packet, pics, bank, setting, check
        )
        for c in batch:
            r = next(a for a in answers["decisions"] if a["id"] == c["id"])
            c["transaction_review"] = r
            if r["status"] == "supported":
                initial = [
                    v
                    for v in c["reviews"].values()
                    if v["status"] == "supported" and v["rule"] == r["kind"]
                ]
                if not initial:
                    continue
                c.update(
                    status="confirmed",
                    adjudicated_mechanism=r["mechanism"],
                    basis="transaction countertest with an observed action and a validated service change",
                    level=min(
                        [r["level"], *[v["level"] for v in initial]], key=ORD.get
                    ),
                    business=r["business"]
                    if all(v["business"] == r["business"] for v in initial)
                    else "uncertain",
                )
                for k in ("before", "after"):
                    c[k] = list(dict.fromkeys(r[k] + c[k]))
            else:
                c["basis"] = (
                    "transaction countertest did not resolve the disputed finding"
                )
    out["findings"] = [c for c in out["decisions"] if c["status"] == "confirmed"]
    save(base / (label + ".json"), out)
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--nav", default="sol-test")
    p.add_argument("--controls", action="store_true")
    p.add_argument("--settings", nargs="+", default=["sol-medium", "astra-medium"])
    a = p.parse_args()
    if a.controls:
        rows = [dict(role="control", task=k, control=True) for k in CONTROLS]
    else:
        rows = pilot()

    def run(job):
        r, s = job
        v = settle(r, a.nav, setting=s)
        print(r["role"], r["task"], s, len(v["findings"]), flush=True)

    with ThreadPoolExecutor(15) as pool:
        list(pool.map(run, [(r, s) for r in rows for s in a.settings]))
