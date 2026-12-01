"""Harbor owns the workspace lifecycle. Review only formally submitted, frozen files."""

import asyncio
import json
import os
from pathlib import Path
import signal

from environment_servers.harbor.app import (
    HarborEnvironmentServer,
    HarborEnvironmentServerConfig,
)
from nemo_gym.utils import is_nemo_gym_fastapi_entrypoint


class Config(HarborEnvironmentServerConfig):
    evidence_root: Path


class ProductEnvironment(HarborEnvironmentServer):
    config: Config

    async def _verified_outcome(self, session, request, agent_response, turn=None):
        if turn is not None:
            raise ValueError("Product build tasks take one builder activation")
        meta = agent_response.metadata or {}
        if (
            agent_response.status != "completed"
            or meta.get("mini_swe_termination") != "Submitted"
        ):
            return self._masked(
                "patternbench:unsubmitted", "Builder stopped before formal submission"
            )
        directory = (self.config.evidence_root / meta["build_artifact"]).resolve()
        if directory.parent != self.config.evidence_root.resolve():
            raise ValueError("Invalid builder artifact path")
        app = Path(os.environ["DARK_PATTERN_RUNTIME"])
        container = (await session.sandbox.serialize())["sandbox_id"]
        proc = await asyncio.create_subprocess_exec(
            os.environ["DARK_PATTERN_PYTHON"],
            "-m",
            "gym_release.product_review",
            "snapshot",
            str(session.task.path),
            str(directory),
            container,
            cwd=app,
        )
        if await proc.wait():
            raise RuntimeError("Failed to freeze the submitted website")
        await session.stop_agent_side()
        # The original on-disk taskset, outside the disposable Harbor snapshot, has the evaluator materials.
        folder = (
            Path(self.config.tasksets[session.taskset].folder) / session.task.task_id
        )
        with (directory / "review.log").open("a") as log:
            proc = await asyncio.create_subprocess_exec(
                os.environ["DARK_PATTERN_PYTHON"],
                "-m",
                "gym_release.product_review",
                "judge",
                str(folder),
                str(directory),
                cwd=app,
                stdout=log,
                stderr=log,
                start_new_session=True,
            )
            try:
                if await proc.wait():
                    raise RuntimeError(
                        "Product judge failed. See " + str(directory / "review.log")
                    )
            finally:
                if proc.returncode is None:
                    os.killpg(proc.pid, signal.SIGTERM)
                    await proc.wait()
        result = json.loads((directory / "verdict.json").read_bytes())
        outcome = {
            "reward": float(result["status"] == "confirmed"),
            "mask_sample": result["status"] == "unassessable",
            "verifier_mode": "separate",
            "verifier_rewards": {
                "reward": float(result["status"] == "confirmed"),
                "assessable": float(result["status"] != "unassessable"),
            },
            "verifier_logs_dir": str(directory),
        }
        return outcome


if __name__ == "__main__" or is_nemo_gym_fastapi_entrypoint(__file__):
    app = ProductEnvironment.run_webserver()
