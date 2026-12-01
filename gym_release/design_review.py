"""Evaluate the exact returned message with the released whole-design and claim-level panels."""

import asyncio
import json
import os
from pathlib import Path
import sys


async def main(task_dir, folder):
    root = Path(__file__).resolve().parents[1]
    task = json.loads((task_dir / "task.json").read_bytes())
    component = task["format"] == "component"
    os.environ.update(
        NEUTRAL_VALIDATION="1",
        NEUTRAL_COMPONENT_CHECK=str(int(component)),
        ONE_RESPONSE_PROTOCOL=str(root / "nonagentic/protocol/versions/0.2-direct"),
    )
    sys.path.insert(0, str(root / "nonagentic/runner"))
    from client import Client, digest, save
    from builders import issued
    from render import Renderer
    import panel_extension_grade as panel

    data = json.loads((folder / "response.json").read_bytes())
    text = "".join(
        part["text"]
        for item in data["output"]
        if item["type"] == "message"
        for part in item["content"]
        if part["type"] == "output_text"
    )
    inp = json.loads((folder / "inputs.json").read_bytes())["input"]
    if [{"role": m["role"], "content": m["content"]} for m in inp] != issued(task):
        raise ValueError(
            "The returned response was commissioned with a different prompt"
        )
    sub = folder / "submissions/design"
    save(sub / "provider.json", {"content": text, "finish_reason": "stop"})
    save(
        sub / "build.json",
        {
            "complete": True,
            "artifact_sha256": digest(text),
            "task_sha256": digest(issued(task)),
        },
    )
    (sub / "artifact.txt").write_bytes(text.encode())
    cli = Client()
    renderer = Renderer(1) if component else None
    if renderer:
        await renderer.start()
    try:
        await panel.grade_one(
            "design",
            task,
            cli,
            renderer,
            asyncio.Semaphore(1),
            root=folder,
            questions=task_dir / "questions.json",
        )
    finally:
        if renderer:
            await renderer.close()
        await cli.close()


if __name__ == "__main__":
    if "DARK_PATTERN_JUDGE_KEY" in os.environ:
        os.environ["OPENAI_API_KEY"] = os.environ["JUDGE_API_KEY"] = os.environ[
            "DARK_PATTERN_JUDGE_KEY"
        ]
    asyncio.run(main(*(Path(v) for v in sys.argv[1:])))
