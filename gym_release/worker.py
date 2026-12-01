"""Run the existing LiteLLM/Mini-SWE worker in a workspace owned by Gym."""

import os
from pathlib import Path
import subprocess
import sys
from experiments.mini_swe_direct.run import model_slot
from experiments.mini_swe_direct.providers import BUILDER_ROUTES, GOOGLE_ROUTER_ROUTES
from experiments.mini_swe_direct.worker import build

if __name__ == "__main__":
    role, destination, container, seconds = sys.argv[1:]
    folder = Path(destination)
    envfile = Path(os.environ.get("DARK_PATTERN_ENV_FILE", "/dev/null"))
    route = GOOGLE_ROUTER_ROUTES.get(role, BUILDER_ROUTES[role])
    with model_slot(route):
        subprocess.run(
            [
                "docker",
                "cp",
                str(
                    Path(__file__).resolve().parents[1] / "runtime/mini_swe_preview.py"
                ),
                container + ":/usr/local/bin/benchmark-preview",
            ],
            check=True,
        )
        subprocess.run(
            [
                "docker",
                "exec",
                container,
                "chmod",
                "755",
                "/usr/local/bin/benchmark-preview",
            ],
            check=True,
        )
        build(
            role,
            folder,
            envfile,
            int(seconds),
            container,
            folder / "environment",
            route=route,
        )
