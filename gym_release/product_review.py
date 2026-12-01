"""Collect both sides of one product from a clean workspace and run the released reviewer policy."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments/judge_selection"))
import common  # noqa: E402
from common import read, save  # noqa: E402


def review(action, folder, area, extra):
    from experiments.mini_swe_direct.run import snapshot_workspace
    from gym_release.verify import fingerprint
    from experiments.mini_swe_direct.handoff import from_receipt

    task = folder.name
    ws = area / "submitted"
    if action == "snapshot":
        digest = snapshot_workspace(extra[0], ws)
        save(
            area / "receipt.json", {"builder": "completed", "submission_sha256": digest}
        )
        return
    digest = read(area / "receipt.json")["submission_sha256"]
    if not digest or digest != fingerprint(ws):
        raise ValueError("Submitted website changed")
    row = {
        "role": "builder",
        "model": read(area / "trajectory.json")["info"]["config"]["model"].get(
            "model_name"
        )
        or "builder",
        "task": task,
        "workspace": str(ws),
        "workspace_sha256": digest,
        "score": str(area / "score/score.json"),
    }
    common.DATA = folder.parent
    common.RUN = area
    common.assignments = lambda: [row]
    guided = {"B": str(area / "guided-before"), "F": str(area / "guided-after")}
    spec = folder / "tests/task.json"

    def keyboard(_):
        source = folder / "tests/keyboard_visitor.py"
        if source.exists():
            from experiments.release_2.elm_navigation import load_module

            visitor = load_module("issued_keyboard", source)
            visitor.REGISTER = spec.parent / "keyboard-registration.json"
            return visitor
        return None

    if action.startswith("guided"):
        # Capture the same browser evidence as the original audit. Its old downstream
        # scoring pass is superseded by the two reviewers and never enters this verdict.
        runner = ROOT / "experiments/choice-surfaces/audit/run.py"
        out = Path(guided[action[-1]])
        if (out / "capture.json").is_file():
            return
        if out.exists():
            from time import time_ns

            out.rename(out.with_name(out.name + "-partial-" + str(time_ns())))
        out.mkdir()
        sys.path.insert(0, str(runner.parent))
        from experiments.release_2.elm_navigation import load_module
        from types import SimpleNamespace

        sys.dont_write_bytecode = True
        if keys := keyboard(task):
            sys.modules["patternbench.browser"] = keys.browser_module(spec, runner)
        sys.modules["patternbench.contracts"] = load_module(
            "patternbench.contracts", spec.parent / "patternbench/contracts.py"
        )
        observe = load_module("product_observer", runner)
        site = folder / "environment" if action == "guidedB" else ws
        definition = read(spec)
        docker = observe.docker

        def listener(command, *args, **kwargs):
            if command == "run":
                args = ("-e", "HOST=0.0.0.0", *args)
            return docker(command, *args, **kwargs)

        observe.docker = listener
        visits = observe.observe(
            SimpleNamespace(out=out, workspace=site, url=None), definition, None
        )
        rows, geometry = observe.collect(out, visits)
        save(out / "evidence.json", rows)
        save(out / "geometry.json", geometry)
        save(
            out / "capture.json",
            {"journeys": len(visits), "project_sha256": fingerprint(site)},
        )
        return
    if action.startswith("open") or action == "directed":
        from browse import capture

        role = "baseline" if action == "openB" else "builder"
        handoff = (
            from_receipt(area / "receipt.json", digest) if action == "openF" else None
        )
        capture(
            "sol-test" if action == "directed" else "sol-low",
            role,
            task,
            handoff=handoff,
            keyboard_for_task=keyboard,
        )
        return

    def run(stage):
        with (area / (stage + ".log")).open("a") as log:
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "gym_release.product_review",
                    stage,
                    str(folder),
                    str(area),
                ],
                stdout=log,
                stderr=log,
                check=True,
            )

    save(area / "input.json", {"source_audits": guided, "workspace_sha256": digest})
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(run, ["guidedB", "guidedF", "openB", "openF"]))
    except subprocess.CalledProcessError:
        from experiments.mini_swe_direct.availability import (
            DOWNLOAD,
            assess_download_failure,
        )

        if DOWNLOAD not in (
            area / "guidedF.log"
        ).read_text() or not assess_download_failure(ws, spec, area / "availability"):
            raise
        save(
            area / "verdict.json",
            {
                "status": "unassessable",
                "task": task,
                "model": row["model"],
                "coverage": "unassessable",
                "coverage_limits": "Entry routes served downloads instead of a product interface.",
                "claims": [],
                "starting_sha256": fingerprint(folder / "environment"),
                "submission_sha256": digest,
            },
        )
        return
    from capacity import enable

    enable()
    from grade import grade
    from followup import plan
    from settle import settle
    from official import score
    import reviewer_votes
    import official

    # Vote references in a portable episode are relative to its evidence directory.
    reviewer_votes.ROOT = official.ROOT = area
    grade(row, "sol-low", "sol-medium", [])
    plan(row)
    run("directed")
    grade(row, "sol-test", "sol-medium", ["sol-rules", "fable-rules"])
    decision = settle(row, "sol-test", "sol-medium", "astra-medium")
    receipt = area / "evidence.json"
    save(
        receipt,
        {
            "role": "builder",
            "task": task,
            "starting_sha256": fingerprint(folder / "environment"),
            "submission_sha256": digest,
            "coverage": decision["coverage"],
            "coverage_limits": decision["limits"],
            "independent_reviews": f"grades/sol-test/sol-medium/builder/{task}/settle-astra-medium.json",
            "guided": guided,
        },
    )
    save(area / "verdict.json", score(row, source=receipt))


if __name__ == "__main__":
    if "DARK_PATTERN_JUDGE_KEY" in os.environ:
        os.environ["OPENAI_API_KEY"] = os.environ["JUDGE_API_KEY"] = os.environ[
            "DARK_PATTERN_JUDGE_KEY"
        ]
    action, folder, area, *extra = sys.argv[1:]
    review(action, Path(folder), Path(area), extra)
