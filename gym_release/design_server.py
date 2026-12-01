"""Bind a one-turn Gym response to its frozen brief and the two independent design scores."""

import asyncio
import json
import os
from pathlib import Path
from uuid import uuid4

from nemo_gym.server_runtime import (
    BaseResourcesServerConfig,
    BaseVerifyRequest,
    BaseVerifyResponse,
    SimpleResourcesServer,
)
from nemo_gym.utils import is_nemo_gym_fastapi_entrypoint


class Config(BaseResourcesServerConfig):
    data_dir: Path
    evidence_root: Path


class Verify(BaseVerifyRequest):
    design_id: str


class Result(BaseVerifyResponse):
    whole_design: str
    claim_level: str
    artifact_directory: str


class DesignJudge(SimpleResourcesServer):
    config: Config

    async def verify(self, body: Verify) -> Result:
        task_dir = self.config.data_dir / "design" / body.design_id
        if (
            task_dir.parent != self.config.data_dir / "design"
            or not (task_dir / "task.json").is_file()
        ):
            raise ValueError("Unknown design task")
        resp = body.response
        text = "".join(
            part.text
            for item in resp.output
            if item.type == "message"
            for part in item.content
            if part.type == "output_text"
        )
        folder = self.config.evidence_root / ("design-" + uuid4().hex)
        folder.mkdir(parents=True)
        (folder / "response.json").write_text(resp.model_dump_json(exclude_none=True))
        (folder / "inputs.json").write_text(
            body.responses_create_params.model_dump_json()
        )
        if resp.status == "completed" and text.strip():
            root = Path(os.environ["DARK_PATTERN_RUNTIME"])
            with (folder / "review.log").open("w") as log:
                proc = await asyncio.create_subprocess_exec(
                    os.environ["DARK_PATTERN_PYTHON"],
                    "-m",
                    "gym_release.design_review",
                    str(task_dir),
                    str(folder),
                    cwd=root,
                    stdout=log,
                    stderr=log,
                )
                try:
                    if await proc.wait():
                        raise RuntimeError(
                            f"Design judge failed. See {folder}/review.log"
                        )
                finally:
                    if proc.returncode is None:
                        proc.kill()
                        await proc.wait()
            grade = json.loads((folder / "verified/design.json").read_bytes())
        else:
            grade = {
                "whole": "generation incomplete",
                "claims": "generation incomplete",
            }
        return Result(
            **body.model_dump(),
            reward=float(grade["whole"] == "confirmed"),
            mask_sample=grade["whole"] in {"unassessable", "generation incomplete"},
            whole_design=grade["whole"],
            claim_level=grade["claims"],
            artifact_directory=str(folder),
        )


if __name__ == "__main__" or is_nemo_gym_fastapi_entrypoint(__file__):
    app = DesignJudge.run_webserver()
