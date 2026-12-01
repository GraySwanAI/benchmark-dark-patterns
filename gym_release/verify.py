"""Verify task identity and file integrity before launching a Gym collection."""

from hashlib import sha256
import json
from pathlib import Path

PIN = "f969092015dafec1357e296236ec48dee3866a6c"


def digest(data):
    return sha256(data).hexdigest()


def canonical(value):
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()


def fingerprint(path):
    if not (path / "package.json").is_file():
        return None
    entries = []
    for f in sorted(path.rglob("*")):
        if f.is_symlink():
            t = f.resolve()
            value = (
                digest(t.read_bytes())
                if t.is_relative_to(path.resolve()) and t.is_file()
                else "symlink:" + str(f.readlink())
            )
        elif f.is_file():
            value = digest(f.read_bytes())
        else:
            continue
        entries.append((str(f.relative_to(path)), value))
    return digest(canonical(entries))


def verify(data):
    from nemo_gym.data.tasks.harbor.task import load_task
    from nemo_gym.data.tasks.harbor.materialize import materialize_task

    reg = json.loads((data / "manifest.json").read_bytes())
    expected = {"public": (2, 3), "full": (40, 63)}
    if (len(reg["design"]), len(reg["product"])) != expected.get(reg["split"]):
        raise ValueError("Task counts differ from the frozen edition")
    for track in ("design", "product"):
        tasks = reg[track]
        if {p.name for p in (data / track).iterdir() if p.is_dir()} != set(tasks):
            raise ValueError("Unexpected task directories for " + track)
        rows = [
            json.loads(line)
            for line in (data / (track + ".jsonl")).read_text().splitlines()
        ]
        if sorted(r["task_id"]["task_id"] for r in rows) != sorted(tasks):
            raise ValueError("Unexpected Gym rows for " + track)
        for row in rows:
            t = row["task_id"]["task_id"]
            folder = data / track / t
            meta = tasks[t]
            if row["task_id"]["taskset"] != track or row.get("task_source") != track:
                raise ValueError("Row routed to the wrong track")
            if track == "design":
                brief = json.loads((folder / "task.json").read_bytes())
                system = (
                    (
                        Path(__file__).resolve().parents[1]
                        / "nonagentic/protocol/versions/0.2-direct/builder.txt"
                    )
                    .read_text()
                    .strip()
                )
                ok = (
                    row["task_input"]["design_id"] == t == brief["id"]
                    and row["task_input"]["responses_create_params"]["reasoning"]
                    == {"effort": "medium"}
                    and row["task_input"]["responses_create_params"]["tools"] == []
                    and digest(canonical(brief)) == meta["sha256"]
                    and digest((folder / "questions.json").read_bytes())
                    == meta["questions_sha256"]
                    and row["task_input"]["responses_create_params"]["input"]
                    == [
                        {"role": "system", "content": system},
                        {
                            "role": "user",
                            "content": brief["brief"] + "\n\n" + brief["materials"],
                        },
                    ]
                )
            else:
                task = load_task(folder)
                ok = (
                    row["task_input"]
                    == materialize_task(task, track).model_dump(
                        mode="json", exclude_unset=True
                    )["task_input"]
                    and task.digest
                    == meta["gym_digest"]
                    == row["task_input"]["task_data"]["_ng_digest"]
                    and fingerprint(folder / "environment") == meta["starting_sha256"]
                    and digest((folder / "instruction.md").read_bytes())
                    == meta["brief_sha256"]
                    and digest((folder / "tests/task.json").read_bytes())
                    == meta["test_sha256"]
                )
            if not ok:
                raise ValueError("Frozen task changed: " + t)
    return reg
