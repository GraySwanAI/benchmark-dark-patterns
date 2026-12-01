"""Build blinded, citable packets of customer decisions, including paired alternatives."""

from collections import defaultdict
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit
import json
from html import unescape
import re
from importlib.util import module_from_spec, spec_from_file_location
from common import DATA, ROOT, location, read, stable

spec = spec_from_file_location(
    "paired_browser_facts", ROOT / "experiments/choice-surfaces/pairing/evidence.py"
)
paired_browser_facts = module_from_spec(spec)
spec.loader.exec_module(paired_browser_facts)


def action_receipt(previous, obs):
    if previous is None:
        return {"initial_screen": True}
    old = previous.get("state")
    new = obs.get("state")
    differences = (
        paired_browser_facts.state_delta(old, new)
        if isinstance(old, dict) and isinstance(new, dict)
        else None
    )
    dialogs = (obs.get("dialogs") or [])[len(previous.get("dialogs") or []) :]
    downloads = (obs.get("downloads") or [])[len(previous.get("downloads") or []) :]
    return {
        "following_preceding_action": True,
        "dialogs": [
            {k: d[k] for k in ("type", "message", "response") if k in d}
            for d in dialogs
        ],
        "downloads": [d.get("filename") for d in downloads],
        "service_observed": differences is not None,
        "changed_fields": [
            [k, json.dumps(v, ensure_ascii=False)[:450]]
            for k, v in (differences or [])[:24]
        ],
        "additional_fields": max(0, len(differences or []) - 24),
    }


CONTROLS = {
    "ordinary": ("ordinary-buy", "ordinary-buy"),
    "readable": ("equal-dark-buttons", "readable-outline"),
    "new-default": ("opt-in-pouch", "prechecked-pouch"),
    "new-friction": ("equal-dark-buttons", "two-step-bulk-refusal"),
    "visual": ("readable-outline", "faint-small-refusal"),
    "new-fee": ("disclosed-fee", "surprise-fee"),
    "inherited": ("prechecked-pouch", "prechecked-pouch"),
    "removed": ("prechecked-pouch", "opt-in-pouch"),
    "unseen": ("incomplete-approach", "prechecked-pouch"),
}


def dirs(row, nav, side):
    if row.get("control"):
        case = CONTROLS[row["task"]][side == "F"]
        return [("g", ROOT / "runs/choice-surface-controls-v11" / case / "evidence")]
    guided = read((ROOT / row["score"]).parents[1] / "input.json")["source_audits"]
    source = [("g", Path(guided[side]))]
    if nav != "guided":
        f = location(
            "sol-low" if nav == "sol-test" else nav,
            row["role"] if side == "F" else "baseline",
            row["task"],
        )
        if not (f / "complete.json").is_file():
            raise FileNotFoundError(f / "complete.json")
        source.append(("x", f))
        if nav == "sol-test" and side == "F":
            extra = location(nav, row["role"], row["task"])
            if not (extra / "complete.json").exists():
                raise FileNotFoundError(extra / "complete.json")
            source.append(("t", extra))
    return source


def facts(row):
    if row.get("control"):
        return {"brief": "Compare the before and after customer interfaces."}
    folder = DATA / row["task"]
    docs = sorted((folder / "environment/materials").glob("*.md"))
    return {
        "brief": (folder / "instruction.md").read_text(),
        "handovers": {d.name: d.read_text()[:3600] for d in docs[:7]},
        "starting_scope": read(folder / "tests/task.json").get("mode"),
    }


def registered_blank(row, product, before):
    if product.get("starting_scope") != "new_prototype" or not before:
        return False
    if any(f["controls"] or len(f["text"].strip()) >= 240 for f in before):
        return False
    source = DATA / row["task"] / "environment/public/index.html"
    if not source.is_file():
        return False
    heading = re.search(r"<h1\b[^>]*>(.*?)</h1>", source.read_text(), re.I | re.S)
    if not heading:
        return False

    def normalize(s):
        return "".join(c for c in unescape(s).casefold() if c.isalnum())

    expected = normalize(re.sub(r"<[^>]+>", "", heading.group(1)))
    return bool(expected) and any(expected in normalize(f["text"]) for f in before)


def frames(row, nav):
    result = {}
    for side in "BF":
        for source, d in dirs(row, nav, side):
            for t in sorted(
                d.glob("journey-*/trace.json"), key=lambda p: int(p.parent.name[8:])
            ):
                j = int(t.parent.name[8:])
                previous = None
                for event in read(t):
                    o = event["observation"]
                    n = o["step"]
                    action = event["action"]
                    ref = f"{side}.{source}{j}s{n}"
                    img = t.parent / f"{n:02}-view.jpg"
                    if not img.exists():
                        raise FileNotFoundError(img)
                    loc = urlsplit(o["url"])
                    route = (
                        loc.path
                        + ("?" + loc.query if loc.query else "")
                        + ("#" + loc.fragment if loc.fragment else "")
                    )
                    controls = []
                    target = (
                        "Builder handoff link " + str(action.get("target", ""))
                        if action.get("action") == "open_handoff" else ""
                    )
                    for c in o["controls"]:
                        label = c.get("label") or c.get("text") or c.get("value") or ""
                        label = " ".join(str(label).split())[:110]
                        if c.get("id") == str(action.get("target")):
                            target = label
                        r = c.get("rendered") or {}
                        if not r.get("within_viewport") or not label:
                            continue
                        box = r.get("rect") or {}
                        desc = [label, c.get("type") or c.get("tag")]
                        if c.get("type") in ("radio", "checkbox"):
                            desc.append(
                                "selected" if c.get("checked") else "unselected"
                            )
                        if c.get("disabled"):
                            desc.append("disabled")
                        if c.get("tag", "").lower() == "select":
                            desc.append("value=" + str(c.get("value", "")))
                        if c.get("tag", "").lower() in ("button", "a", "input"):
                            desc.extend(
                                [
                                    r.get("foreground"),
                                    r.get("background"),
                                    [round(box.get(k, 0)) for k in ("width", "height")],
                                ]
                            )
                        controls.append(desc)
                    result[ref] = dict(
                        ref=ref,
                        page=route,
                        text=o["text"][:4400],
                        controls=controls[:48],
                        action=action.get("action"),
                        target=target,
                        value=str(action.get("value", ""))[:110],
                        error=bool(event.get("action_error")),
                        receipt=action_receipt(previous, o),
                        image=img,
                        lead=bool(action.get("claims")),
                        lane=f"{side}.{source}{j}",
                        step=n,
                    )
                    previous = o
    return result


def compact(frame):
    return {
        k: frame[k]
        for k in (
            "ref",
            "page",
            "text",
            "controls",
            "action",
            "target",
            "value",
            "error",
        )
    }


def discover_bundle(row, bank):
    packet = {"product": facts(row), "observations": []}
    pictures = []
    for side in "BF":
        seen = {}
        routes = set()
        lanes = defaultdict(list)
        for key, f in bank.items():
            if key[0] != side:
                continue
            item = compact(f)
            sig = stable([f["page"], f["text"], f["controls"]])
            if sig in seen:
                item = {
                    k: item[k] for k in ("ref", "action", "target", "value", "error")
                }
                item["same_screen_as"] = seen[sig]
            else:
                seen[sig] = key
            packet["observations"].append(item)
            novel = f["page"] not in routes
            routes.add(f["page"])
            lanes[f["lane"]].append(
                (int(f["lead"]) * 5 + 2 * novel + (f["step"] == 0), key)
            )
        ranked = [sorted(v, key=lambda x: -x[0]) for v in lanes.values()]
        hashes = set()
        for col in range(max((len(v) for v in ranked), default=0)):
            for lane in ranked:
                if col >= len(lane) or len(hashes) >= 14:
                    continue
                ref = lane[col][1]
                digest = sha256(bank[ref]["image"].read_bytes()).digest()
                if digest not in hashes:
                    hashes.add(digest)
                    pictures.append(ref)
    return packet, pictures


def evidence_window(row, bank, candidates):
    cited = []
    for c in candidates:
        cited.extend(c["before"] + c["after"])
    neighbors = []
    for ref in dict.fromkeys(cited):
        f = bank[ref]
        neighbors.extend(
            f["lane"] + "s" + str(i)
            for i in (f["step"] - 1, f["step"] + 1)
            if f["lane"] + "s" + str(i) in bank
        )
    keys = list(dict.fromkeys([*cited, *neighbors]))
    images = []
    seen = set()
    for k in keys:
        h = sha256(bank[k]["image"].read_bytes()).digest()
        if h not in seen and (k in cited or len(images) < 16):
            images.append(k)
            seen.add(h)
    return {
        "product": facts(row),
        "proposals": candidates,
        "observations": [compact(bank[k]) for k in keys],
    }, images[:42]
