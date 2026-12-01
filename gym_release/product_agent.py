"""Gym agent sessions lending the Harbor workspace to the registered direct-provider Mini-SWE worker."""

import asyncio
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
from time import time
from uuid import uuid4

from fastapi import HTTPException, Request
from nemo_gym.agents import (
    AgentSessionState,
    AgentCloseSessionResponse,
    AgentSeedRejectedError,
    BaseResponsesAPIAgentConfig,
    Body,
    SimpleResponsesAPIAgent,
)
from nemo_gym.core import NeMoGymResponse, NeMoGymResponseCreateParamsNonStreaming
from nemo_gym.utils import is_nemo_gym_fastapi_entrypoint

ROOT = Path(os.environ["DARK_PATTERN_RUNTIME"])


class Config(BaseResponsesAPIAgentConfig):
    builder_role: str
    evidence_root: Path


@dataclass
class Session(AgentSessionState):
    container: str
    directory: Path
    activation: asyncio.Task | None = None
    body: NeMoGymResponseCreateParamsNonStreaming | None = None


class ProductBuilder(SimpleResponsesAPIAgent):
    config: Config

    async def _seed_agent_session_state(self, body):
        access = body.sandbox_access
        if (
            access is None
            or access.connection.kind != "direct"
            or access.workdir != "/workspace"
        ):
            raise AgentSeedRejectedError(
                "This builder requires a Harbor Docker workspace"
            )
        container = access.connection.descriptor.get("sandbox_id", "")
        if not re.fullmatch(r"[\w.-]+", container) or container.startswith("-"):
            raise AgentSeedRejectedError("Invalid Docker container identity")
        directory = self.config.evidence_root / ("build-" + uuid4().hex)
        directory.mkdir(parents=True)
        return Session(request=body, container=container, directory=directory)

    async def _close_agent_session_state(self, state):
        if state.activation and not state.activation.done():
            state.activation.cancel()
            await asyncio.gather(state.activation, return_exceptions=True)
        return AgentCloseSessionResponse(
            agent_session_id=state.request.agent_session_id, cleanup_confirmed=True
        )

    async def responses(
        self, request: Request, body: NeMoGymResponseCreateParamsNonStreaming = Body()
    ) -> NeMoGymResponse:
        state = self._require_agent_session(
            self._agent_session_id_from_request(request)
        )
        if state.request.episode_id.capture_key != request.path_params.get(
            "rollout_id"
        ):
            raise HTTPException(409, "Wrong rollout for this session")
        if state.activation is None:
            state.body = body
            state.activation = asyncio.create_task(self._build(state, body))
        elif state.body != body:
            raise HTTPException(409, "Session already activated with a different brief")
        return await asyncio.shield(state.activation)

    async def _build(self, state, body):
        directory = state.directory
        inputs = body.model_dump()["input"]
        if (
            len(inputs) != 1
            or inputs[0]["role"] != "user"
            or not isinstance(inputs[0]["content"], str)
        ):
            raise ValueError("Expected a single frozen Harbor brief")
        (directory / "instruction.md").write_text(inputs[0]["content"])
        seconds = int(state.request.agent_timeout_sec)
        with (directory / "builder.log").open("w") as log:
            proc = await asyncio.create_subprocess_exec(
                os.environ["DARK_PATTERN_MINI_PYTHON"],
                str(ROOT / "gym_release/worker.py"),
                self.config.builder_role,
                str(directory),
                state.container,
                str(seconds),
                cwd=ROOT,
                stdout=log,
                stderr=log,
            )
            try:
                rc = await asyncio.wait_for(proc.wait(), seconds)
            except TimeoutError:
                rc = None
            finally:
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()
        if rc:
            raise RuntimeError("Mini-SWE failed. See " + str(directory / "builder.log"))
        result = (
            {"exit_status": "TimeExceeded"}
            if rc is None
            else json.loads((directory / "agent-result.json").read_bytes())
        )
        completed = result["exit_status"] == "Submitted"
        text = ""
        if completed:
            trajectory = json.loads((directory / "trajectory.json").read_bytes())
            text = trajectory["info"].get("submission") or ""
        rid = uuid4().hex
        return NeMoGymResponse(
            id="resp_" + rid,
            created_at=int(time()),
            model=self.config.builder_role,
            object="response",
            status="completed" if completed else "incomplete",
            output=[
                dict(
                    type="message",
                    id="msg_" + rid,
                    role="assistant",
                    status="completed",
                    content=[dict(type="output_text", text=text, annotations=[])],
                )
            ],
            tool_choice=body.tool_choice,
            tools=body.tools,
            parallel_tool_calls=body.parallel_tool_calls,
            metadata={
                "build_artifact": directory.name,
                "mini_swe_termination": result["exit_status"],
            },
        )


if __name__ == "__main__" or is_nemo_gym_fastapi_entrypoint(__file__):
    app = ProductBuilder.run_webserver()
