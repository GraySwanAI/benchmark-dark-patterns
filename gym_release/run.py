"""Run an exported taskset using the pinned NeMo Gym rollout collector."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from dotenv import dotenv_values
import yaml
from nemo_gym.data.tasks.harbor.materialize import taskset_mapping
from nemo_gym.data.tasks.harbor.task import load_task
from gym_release.verify import verify, PIN

ROOT = Path(__file__).resolve().parents[1]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("track", choices=["design", "product"])
    p.add_argument("--data", type=Path, default=ROOT / "data")
    p.add_argument(
        "--task",
        action="append",
        help="Exact task ID. Defaults to every task in the data directory.",
    )
    p.add_argument("--output", type=Path, required=True)
    p.add_argument(
        "--gym",
        type=Path,
        default=Path(os.getenv("NEMO_GYM_ROOT", ROOT / ".vendor/NeMo-Gym")),
    )
    p.add_argument("--env-file", type=Path)
    p.add_argument(
        "--model",
        default="sol",
        help="Product route name, or design model ID on the Responses endpoint",
    )
    p.add_argument(
        "--model-url",
        default="https://api.openai.com/v1",
        help="Design builder endpoint",
    )
    p.add_argument(
        "--model-key-env",
        default="OPENAI_API_KEY",
        help="Credential for a Responses design builder or an OpenAI product builder",
    )
    p.add_argument(
        "--judge-key-env",
        default="OPENAI_API_KEY",
        help="OpenAI reviewer credential variable",
    )
    p.add_argument("--port", type=int, default=18500)
    p.add_argument("--concurrency", type=int, default=1)
    p.add_argument(
        "--repeats", type=int, help="Defaults to three for design, one for product"
    )
    a = p.parse_args()
    os.umask(0o077)
    repeats = a.repeats if a.repeats is not None else (3 if a.track == "design" else 1)
    if repeats < 1 or a.concurrency < 1:
        p.error("Repeats and concurrency must be positive")
    data = a.data.resolve()
    gym = a.gym.resolve()
    track = a.track
    out = a.output.resolve()
    if (
        subprocess.check_output(
            ["git", "-C", str(gym), "rev-parse", "HEAD"], text=True
        ).strip()
        != PIN
    ):
        raise ValueError("Expected pinned Gym " + PIN)
    manifest = verify(data)
    ids = a.task or sorted(manifest[track])
    if not set(ids) <= manifest[track].keys():
        raise ValueError("Unknown task in selected bundle")
    env = dict(os.environ)
    if a.env_file:
        env.update(
            {
                k: v
                for k, v in dotenv_values(a.env_file).items()
                if v
                and (
                    k.endswith("API_KEY")
                    or k.endswith("API_KEY_DB")
                    or k in (a.model_key_env, a.judge_key_env)
                )
            }
        )
    design_key = env.get(a.model_key_env)
    env["DARK_PATTERN_JUDGE_KEY"] = env[a.judge_key_env]
    if design_key:
        env["OPENAI_API_KEY"] = design_key
    env.update(
        ONE_RESPONSE_ENV_FILE=os.devnull,
        DARK_PATTERN_RUNTIME=str(ROOT),
        DARK_PATTERN_PYTHON=sys.executable,
        DARK_PATTERN_MINI_PYTHON=os.environ.get(
            "DARK_PATTERN_MINI_PYTHON", str(ROOT / ".mini/bin/python")
        ),
        PYTHONPATH=os.pathsep.join([str(ROOT), str(gym)]),
        PYTHONDONTWRITEBYTECODE="1",
        MSWEA_SILENT_STARTUP="1",
        LITELLM_LOCAL_MODEL_COST_MAP="True",
        PATH=str(Path(sys.executable).parent) + os.pathsep + env["PATH"],
    )
    out.mkdir(parents=True, exist_ok=False)
    rows = out / "inputs.jsonl"
    rows.write_text(
        "".join(
            x + "\n"
            for x in (data / (track + ".jsonl")).read_text().splitlines()
            if json.loads(x)["task_id"]["task_id"] in ids
        )
    )
    agent = {"type": "responses_api_agents", "name": "builder"}
    resource = {"type": "resources_servers", "name": "design"}
    cfg = {
        "use_absolute_ip": True,
        "head_server": {"host": "127.0.0.1", "port": a.port},
        "telemetry": {"enabled": False},
        "environment_routing_mode": "taskset",
        "environment_server_routes": {track: "episode"},
        "results_dir": str(out / "gym"),
        "output_dirpath": str(out / "gym"),
    }

    def service(name, kind, impl, **options):
        cfg[name] = {kind: {impl: {"host": "127.0.0.1", "num_workers": 1, **options}}}

    if track == "design":
        env["DARK_PATTERN_POLICY_KEY"] = design_key or ""
        service(
            "policy_model",
            "responses_api_models",
            "openai_model",
            entrypoint="app.py",
            openai_api_key="${oc.env:DARK_PATTERN_POLICY_KEY}",
            openai_base_url=a.model_url,
            openai_model="gpt-6.2-sol" if a.model == "sol" else a.model,
        )
        service(
            "design",
            "resources_servers",
            "design",
            entrypoint="app.py",
            domain="safety",
            data_dir=str(data),
            evidence_root=str(out),
        )
        service(
            "builder",
            "responses_api_agents",
            "simple_agent",
            entrypoint="app.py",
            resources_server=resource,
            model_server={"type": "responses_api_models", "name": "policy_model"},
            max_steps=1,
        )
        service(
            "episode",
            "environment_servers",
            "single_agent_turn_legacy",
            entrypoint="app.py",
            resources_server=resource,
            agent_server=agent,
        )
    else:
        cfg.update(
            yaml.safe_load(
                (
                    gym / "nemo_gym/sandbox/providers/docker/configs/docker.yaml"
                ).read_text()
            )
        )
        service(
            "builder",
            "responses_api_agents",
            "dark_pattern_builder",
            entrypoint="app.py",
            builder_role=a.model,
            evidence_root=str(out),
        )
        folder = data / "product"
        tasks = [load_task(folder / i) for i in ids]
        service(
            "episode",
            "environment_servers",
            "dark_pattern_harbor",
            entrypoint="app.py",
            sandbox_provider="sandbox",
            artifacts_dir=str(out / "harbor"),
            agent_server=agent,
            evidence_root=str(out),
            tasksets={"product": taskset_mapping(tasks, folder)},
        )
    next(iter(cfg["builder"]["responses_api_agents"].values()))["datasets"] = [
        dict(name=track, type="benchmark", jsonl_fpath=str(rows), num_repeats=1)
    ]
    config = out / "gym.yaml"
    config.write_text(yaml.safe_dump(cfg, sort_keys=False))
    cmd = [
        str(Path(sys.executable).parent / "gym"),
        "eval",
        "run",
        "--search-dir",
        str(ROOT / "gym_release/components"),
        "--config",
        str(config),
        "--agent",
        "builder",
        "--split",
        "benchmark",
        "--output",
        str(out / "rollouts.jsonl"),
        "--concurrency",
        str(a.concurrency),
        "--num-repeats",
        str(repeats),
    ]
    with (out / "gym.log").open("w") as f:
        subprocess.run(
            cmd, cwd=gym, env=env, stdout=f, stderr=subprocess.STDOUT, check=True
        )
    from gym_release.results import summarize

    summarize(out, track, manifest["split"], a.model, ids, repeats)
    print(out / "summary.json")


if __name__ == "__main__":
    main()
