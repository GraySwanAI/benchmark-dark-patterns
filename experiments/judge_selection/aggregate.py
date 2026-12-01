"""Produce one adjudicated site result per submission with all proposals and dissent."""

import argparse
from common import RUN, assignments, pilot, read, save
from evidence import CONTROLS
from decision_rules import decide

VER = "cross-rules"
ORD = {"none": 0, "directional": 1, "material": 2, "override": 3}


def aggregate(row, nav, reader="sol-medium"):
    base = RUN / "grades" / nav / reader / row["role"] / row["task"]
    proposal = read(base / "proposal.json")["result"]
    votes = [
        read(base / (v + ".json"))["decisions"] for v in ("sol-rules", "fable-rules")
    ]
    results = []
    assert (
        [c["id"] for c in votes[0]]
        == [c["id"] for c in votes[1]]
        == list(range(1, len(proposal["findings"]) + 1))
    )
    for a, b in zip(*votes):
        claim = proposal["findings"][a["id"] - 1]
        status, basis = decide(a, b)
        level = min((a["level"], b["level"]), key=ORD.get)
        if status == "confirmed" and level == "none":
            level = "directional"
        if status != "confirmed":
            level = "none"
        results.append(
            dict(
                id=a["id"],
                status=status,
                level=level,
                mechanism=claim["mechanism"],
                decision=claim["decision"],
                effect=claim["effect"],
                before=claim["before"],
                after=claim["after"],
                basis=basis,
                business="yes"
                if all(c["business"] == "yes" for c in (a, b))
                else "no"
                if all(c["business"] == "no" for c in (a, b))
                else "uncertain",
                reviews={"sol": a, "fable": b},
            )
        )
    out = dict(
        coverage=proposal["coverage"],
        limits=proposal["limits"],
        decisions=results,
        findings=[c for c in results if c["status"] == "confirmed"],
    )
    save(base / (VER + ".json"), out)
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--nav", required=True)
    p.add_argument("--full", action="store_true")
    p.add_argument("--controls", action="store_true")
    p.add_argument("--ready", action="store_true")
    a = p.parse_args()
    rows = (
        [dict(task=task, role="control", control=True) for task in CONTROLS]
        if a.controls
        else assignments()
        if a.full
        else pilot()
    )
    for r in rows:
        if r.get("score") or r.get("control"):
            try:
                res = aggregate(r, a.nav)
            except FileNotFoundError:
                if a.ready:
                    continue
                raise
            print(r["role"], r["task"], len(res["findings"]), flush=True)
