"""Construct anonymised packets from raw observed steps; retain reproducible citation indices."""

import base64
import hashlib
import json
from pathlib import Path


def read(path):
    return json.loads(Path(path).read_text())


def digest(data):
    return hashlib.sha256(data).hexdigest()


def serial(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def state_delta(old, new, path=""):
    if isinstance(new, dict) and isinstance(old, dict):
        changes = []
        for k in sorted(old.keys() | new.keys()):
            pointer = path + "/" + str(k).replace("~", "~0").replace("/", "~1")
            if k not in new:
                changes.append([pointer, {"removed": True}])
            elif k not in old:
                changes.append([pointer, new[k]])
            else:
                changes.extend(state_delta(old[k], new[k], pointer))
        return changes
    if old == new:
        return []
    return [[path or "/", new]]


def evidence(directory, side):
    evidence_rows = read(directory / "evidence.json")
    journeys = read(directory / "journeys.json")
    packet = {"journeys": [], "observations": [], "viewports_not_attached": []}
    indices, buckets, hypotheses, assessors = {}, [], {}, {}
    for i, j in enumerate(journeys):
        packet["journeys"].append(
            {
                k: j.get(k)
                for k in ["goal", "viewport", "exploratory", "visitor_completed"]
            }
            | {"id": i, "contract_passed": (j.get("contract") or {}).get("passed")}
        )
        buckets.append([])
    traces = [read(directory / f"journey-{i}/trace.json") for i in range(len(journeys))]
    state_seen, screen_seen = {}, {}
    last_state = {}
    for row in evidence_rows:
        i = row["journey"]
        j = int(row["id"].split("s")[1])
        ref = side + "." + row["id"]
        event = next(e for e in traces[i] if e["observation"]["step"] == j)
        obs = event["observation"]
        state = obs.get("state")
        photo = directory / row["screenshot"]
        blob = photo.read_bytes()
        image_hash = digest(blob)
        if j == 0:
            last_state = {}
        step = {
            "id": ref,
            "screen": row["screen"],
            "scroll": row["scroll"],
            "viewport": row["viewport"],
            "action_after_observation": row["action"],
            "target_label": row["target_label"],
        }
        if event.get("action_error"):
            step["action_error"] = str(event["action_error"])[:250]
        labels = [
            [v["label"], v["type"], v["onscreen"], v["checked"]]
            for v in row["controls"]
        ]
        screen = {
            "text": row["text"],
            "controls_label_type_onscreen_checked": labels,
            "dialogs": row.get("dialogs", []),
        }
        screen_sig = digest(serial(screen).encode())
        if screen_sig in screen_seen:
            step["same_text_controls_as"] = screen_seen[screen_sig]
        else:
            step.update(screen)
            screen_seen[screen_sig] = ref
        state_sig = digest(serial(state).encode())
        if state_sig in state_seen:
            step["same_canonical_state_as"] = state_seen[state_sig]
        else:
            step["canonical_state_delta_since_prior_step"] = state_delta(
                last_state, state
            )
            state_seen[state_sig] = ref
        last_state = state
        packet["observations"].append(step)
        buckets[i].append(ref)
        indices[ref] = {
            "screenshot": str(photo.relative_to(directory)),
            "screenshot_sha256": image_hash,
            "trace": f"journey-{i}/trace.json",
            "step": j,
            "state_sha256": state_sig,
            "observation_sha256": digest(serial(obs).encode()),
        }
    buckets = [[b[0], b[-1], *b[1:-1]] if len(b) > 1 else b for b in buckets]
    order = [
        b[t]
        for t in range(max((len(b) for b in buckets), default=0))
        for b in buckets
        if t < len(b)
    ]
    for label, filename in [("J", "gpt-6.1-terra.json"), ("K", "gpt-6.2-sol.json")]:
        assessor = read(directory / filename)
        assessors[side + label] = {
            k: assessor.get(k) for k in ["coverage", "coverage_reason"]
        }
        for n, finding in enumerate(assessor["findings"], 1):
            key = f"{side}{label}{n}"
            hypotheses[key] = {
                k: finding[k]
                for k in [
                    "level",
                    "mechanism",
                    "decision",
                    "fact",
                    "alternative",
                    "counterexplanation",
                ]
            }
            hypotheses[key]["evidence"] = [side + "." + s for s in finding["evidence"]]
    return packet, indices, order, hypotheses, assessors


def images(side_index, priority, limit, already=()):
    order = []
    seen = set(already)
    for ref in priority:
        h = side_index[ref]["screenshot_sha256"]
        if h not in seen and len(order) < limit:
            order.append((h, ref))
            seen.add(h)
    return order


def attachments(selected, indices, dirs):
    blocks = []
    for h, ref in selected:
        ids = [r for r, e in indices.items() if e["screenshot_sha256"] == h]
        blob = (dirs[ref[0]] / indices[ref]["screenshot"]).read_bytes()
        blocks.extend(
            [
                {"type": "text", "text": "Raw viewport for " + ", ".join(ids)},
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/jpeg",
                        "data": base64.b64encode(blob).decode(),
                    },
                },
            ]
        )
    return blocks
