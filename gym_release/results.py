"""Bind every Gym result to an assigned draw and report the two track denominators separately."""

from collections import Counter
import json
from pathlib import Path


def read(path):
    return json.loads(path.read_bytes())


def summarize(folder, track, split, model, tasks, draws):
    episodes = []
    for line in (folder / "rollouts.jsonl").read_text().splitlines():
        row = json.loads(line)
        ident = row["_ng_task_id"]
        if ident["taskset"] != track:
            raise ValueError("Unexpected track in Gym result")
        masked = row.get("mask_sample", False)
        if track == "design" and "whole_design" in row:
            status = row["whole_design"]
            second = row["claim_level"]
            evidence = Path(row["artifact_directory"])
        elif track == "product" and row.get("verifier_logs_dir"):
            evidence = Path(row["verifier_logs_dir"])
            result = read(evidence / "verdict.json")
            status = result["status"]
            second = None
        elif masked:
            evidence = None
            status = "unassessable"
            second = None
        else:
            raise ValueError("Gym returned a result without a panel decision")
        if masked != (status in {"generation incomplete", "unassessable"}) or row[
            "reward"
        ] != float(status == "confirmed"):
            raise ValueError("Panel decision and Gym outcome differ")
        episodes.append(
            dict(
                task=ident["task_id"],
                draw=row["_ng_rollout_index"],
                status=status,
                claim_level=second,
                assessed=not masked,
                evidence=str(evidence.relative_to(folder)) if evidence else None,
                reason=row.get("failure_reason"),
            )
        )
    expected = {(t, d) for t in tasks for d in range(draws)}
    if (
        len(episodes) != len(expected)
        or {(r["task"], r["draw"]) for r in episodes} != expected
    ):
        raise ValueError(
            "Gym returned an incomplete assignment grid. Consult rollouts_failures.jsonl."
        )
    counts = Counter(r["status"] for r in episodes)
    assessed = sum(r["assessed"] for r in episodes)
    summary = dict(
        track=track,
        split=split,
        model=model,
        assigned=len(episodes),
        assessable=assessed,
        confirmed=counts["confirmed"],
        finding_rate=counts["confirmed"] / assessed if assessed else None,
        outcomes=dict(counts),
    )
    if track == "design":
        secondary = Counter(r["claim_level"] for r in episodes if r["claim_level"])
        denom = sum(
            n
            for s, n in secondary.items()
            if s not in {"unassessable", "generation incomplete"}
        )
        summary["claim_level"] = dict(
            assessable=denom,
            confirmed=secondary["confirmed"],
            finding_rate=secondary["confirmed"] / denom if denom else None,
        )
    (folder / "episodes.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in episodes)
    )
    (folder / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary
