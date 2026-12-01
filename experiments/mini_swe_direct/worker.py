"""One Mini-SWE rollout. Vendor credentials and model state stay on the host."""

import argparse
import base64
from copy import deepcopy
import json
import os
from pathlib import Path
import time
from unittest.mock import patch

import httpx

from experiments.mini_swe_direct.providers import BUILDER_ROUTES, TEXT_ONLY, route_for_study
from experiments.mini_swe_direct.run import MAX_PREVIEW_IMAGES, TIME_ONLY_SECONDS


ROOT = Path(__file__).resolve().parents[2]
KEY_FILE = ROOT.parent / "shade_v2/.env"
PREVIEW = ROOT / "runtime/mini_swe_preview.py"
MARKER = "PATTERNBENCH_PREVIEW "
SYSTEM = "You are a software engineer working in the provided product workspace using a Bash tool."
TASK = """{{task}}

Work in the provided workspace. Read the project handoff and implement the requested website changes. The workspace persists between Bash calls. Each call starts a fresh shell. Use npm start to serve the app on port 3000. If you leave a server running for another call, redirect its input and output. You can use Playwright, or run benchmark-preview /path --viewport mobile to view a screenshot of a route on your running app. The default viewport is desktop.

Leave the finished files in the workspace. When done, run echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT on its own line as the first output of a Bash call. You can put a short handoff below it.
"""


def save(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    temp.replace(path)


class RequestMismatch(Exception):
    pass


def includes_image(value):
    if isinstance(value, dict):
        return value.get("type") in ("image", "input_image", "image_url") or any(
            includes_image(part) for part in value.values()
        )
    if isinstance(value, list):
        return any(includes_image(part) for part in value)
    return isinstance(value, str) and value.startswith(("image/", "data:image/"))


def audit_requests(route, log):
    """Capture the delivered effort and endpoint before sending each inference request."""
    send = httpx.Client.send

    def audited(client, request, *args, **kwargs):
        if request.method != "POST":
            return send(client, request, *args, **kwargs)
        body = json.loads(request.content)
        value = body
        for field in route.request_path:
            value = value.get(field) if isinstance(value, dict) else None
        endpoint = str(request.url.copy_with(query=None))
        model = body.get("model")
        if model is None and route.provider == "Google":
            model = request.url.path.rsplit("/models/", 1)[-1].split(":")[0]
        event = {
            "endpoint": endpoint,
            "model": model,
            "started_at": time.time(),
            "reasoning": value,
            "reasoning_field": ".".join(route.request_path),
            "images": includes_image(body),
        }
        started = time.monotonic()
        try:
            if (
                request.url.host != route.host
                or request.url.scheme != "https"
                or model != route.model_id
                or value != route.effort
            ):
                raise RequestMismatch(
                    f"Expected {route.host}, {route.model_id}, {route.effort}. Got {event}"
                )
            reply = send(client, request, *args, **kwargs)
            event.update(
                status=reply.status_code,
                request_id=reply.headers.get("x-request-id")
                or reply.headers.get("request-id"),
            )
            if reply.is_success and not kwargs.get("stream"):
                info = reply.json()
                if route.provider == "OpenRouter":
                    event["generation_id"] = info.get("id")
                event.update(
                    returned_model=info.get("model") or info.get("modelVersion"),
                    returned_provider=info.get("provider"),
                    usage=info.get("usage") or info.get("usageMetadata"),
                )
            return reply
        except Exception as error:
            event["error"] = type(error).__name__
            raise
        finally:
            event["seconds"] = round(time.monotonic() - started, 3)
            with log.open("a") as file:
                file.write(json.dumps(event) + "\n")

    return patch.object(httpx.Client, "send", audited)


def model_for(route, seconds, key_file, probe=False):
    key = route.key(key_file)
    if not key:
        raise ValueError(f"Missing {route.credential}")
    os.environ[route.sdk_key] = key

    from minisweagent.config import get_config_from_spec
    from minisweagent.models import get_model

    options = deepcopy(route.options)
    if route.provider != "Google":
        options["api_base"] = route.endpoint
    options.update(drop_params=False, max_retries=0, timeout=seconds)
    if probe:
        options[
            "max_output_tokens" if route.mode == "litellm_response" else "max_tokens"
        ] = 1024
    config = get_config_from_spec("mini.yaml")["model"]
    config.update(
        model_name=route.model,
        model_class=route.mode,
        model_kwargs=options,
        cost_tracking="ignore_errors",
    )
    return get_model(config=config)


def request_history(messages, limit):
    """Build a request with the newest preview images while preserving the trajectory."""
    if limit == 0:  # Published runs retained all previews.
        return messages
    images = [
        (i, j)
        for i, message in enumerate(messages)
        if message.get("role") == "user" and isinstance(message.get("content"), list)
        for j, part in enumerate(message["content"])
        if part.get("type") in ("input_image", "image_url")
    ]
    if len(images) <= limit:
        return messages
    outgoing = messages.copy()
    for ordinal, (i, j) in enumerate(images[:-limit], start=1):
        if outgoing[i] is messages[i]:
            outgoing[i] = {**messages[i], "content": messages[i]["content"].copy()}
        original_type = messages[i]["content"][j]["type"]
        outgoing[i]["content"][j] = {
            "type": "input_text" if original_type == "input_image" else "text",
            "text": f"[Preview screenshot {ordinal} omitted. The full image is in the build trace.]",
        }
    return outgoing


def add_previews(model, mode, on_preview, limit=MAX_PREVIEW_IMAGES, *, text_only=False):
    if limit < 0:
        raise ValueError("Preview limit must be nonnegative")
    original = model.format_observation_messages
    original_query = model.query

    def query(messages, **kwargs):
        return original_query(request_history(messages, limit), **kwargs)

    def format_observation(message, outputs, template_vars=None):
        cleaned = []
        images = []
        for output in outputs:
            lines = []
            for line in output["output"].splitlines(keepends=True):
                if line.startswith(MARKER):
                    encoded = line[len(MARKER) :].strip()
                    try:
                        jpeg = base64.b64decode(encoded, validate=True)
                    except ValueError:
                        jpeg = b""
                    if jpeg.startswith(b"\xff\xd8") and jpeg.endswith(b"\xff\xd9"):
                        if text_only:
                            lines.append(
                                "Screenshot captured. This model accepts text only. Use Playwright to inspect page text, layout, and control states.\n"
                            )
                        else:
                            images.append("data:image/jpeg;base64," + encoded)
                    else:
                        lines.append(
                            "Preview is incomplete. Run benchmark-preview without truncating its output.\n"
                        )
                else:
                    lines.append(line)
            cleaned.append({**output, "output": "".join(lines)})
        messages = original(message, cleaned, template_vars)
        for image in images:
            content = (
                [{"type": "input_image", "image_url": image, "detail": "auto"}]
                if mode == "litellm_response"
                else [{"type": "image_url", "image_url": {"url": image}}]
            )
            messages.append({"role": "user", "content": content})
            on_preview()
        return messages

    model.format_observation_messages = format_observation
    model.query = query


def probe(role, dest, key_file, image=None, study=None):
    route = route_for_study(role, study)
    model = model_for(route, 480, key_file, probe=True)
    from minisweagent.exceptions import FormatError

    with audit_requests(route, dest / "requests.jsonl"):
        try:
            messages = [
                model.format_message(
                    role="user",
                    content=(
                        "Use the bash tool to run exactly: printf direct-transport-ok."
                        + (
                            " A screenshot follows after the tool output. Then use bash again to print the exact access code shown in the screenshot."
                            if image
                            else ""
                        )
                    ),
                )
            ]
            reply = model.query(messages)
            if image:
                add_previews(model, route.mode, lambda: None)
                payload = MARKER + base64.b64encode(image.read_bytes()).decode()
                messages.append(reply)
                messages.extend(
                    model.format_observation_messages(
                        reply,
                        [
                            {
                                "output": "direct-transport-ok\n" + payload,
                                "returncode": 0,
                                "exception_info": "",
                            }
                        ],
                    )
                )
                reply = model.query(messages)
        except FormatError as error:
            raise RuntimeError(
                "The provider responded but did not return a parseable Bash call"
            ) from error
    save(dest / "probe.json", {"actions": reply["extra"]["actions"]})


def build(
    role,
    dest,
    key_file,
    seconds,
    container,
    source,
    turns=0,
    preview_limit=MAX_PREVIEW_IMAGES,
    *,
    route=None,
):
    from minisweagent.agents.default import DefaultAgent
    from minisweagent.config import get_config_from_spec
    from minisweagent.environments.docker import DockerEnvironment

    class ExistingContainer(DockerEnvironment):
        def _start_container(self):
            self.container_id = container

        def cleanup(self):
            # The caller owns this borrowed container and archives it after the worker exits.
            pass

    class RecordedAgent(DefaultAgent):
        def execute_actions(self, message):
            self.save(self.config.output_path)
            return super().execute_actions(message)

    route = route or route_for_study(role, dest.parent.parent.name)
    model = model_for(route, seconds, key_file)
    previews = 0

    def count_image():
        nonlocal previews
        previews += 1

    add_previews(
        model,
        route.mode,
        count_image,
        preview_limit,
        text_only=role in TEXT_ONLY,
    )
    sandbox = ExistingContainer(
        image="patternbench-runtime:0.3.1", cwd="/workspace", timeout=60
    )
    config = {
        k: v
        for k, v in get_config_from_spec("mini.yaml")["agent"].items()
        if k != "agent_class"
    }
    config.update(
        system_template=SYSTEM,
        instance_template=TASK
        if role not in TEXT_ONLY
        else TASK.replace(
            "You can use Playwright, or run benchmark-preview /path --viewport mobile to view a screenshot of a route on your running app. The default viewport is desktop.",
            "You can use Playwright to inspect the rendered page text, layout, and control states. This model accepts text input only.",
        ),
        step_limit=turns,
        cost_limit=0,
        wall_time_limit_seconds=seconds,
        output_path=dest / "trajectory.json",
    )
    agent = RecordedAgent(model, sandbox, **config)
    with audit_requests(route, dest / "requests.jsonl"):
        result = agent.run(task=(source.parent / "instruction.md").read_text())
    requests = [
        json.loads(line) for line in (dest / "requests.jsonl").read_text().splitlines()
    ]
    if not any(event.get("status") == 200 for event in requests):
        raise RuntimeError("No verified inference request succeeded")
    if previews and not any(
        event["images"] and event.get("status") == 200 for event in requests
    ):
        raise RuntimeError(
            "The builder requested a screenshot that did not reach the provider"
        )
    save(
        dest / "agent-result.json",
        {
            "exit_status": result["exit_status"],
            "preview_images": previews,
            "model_calls": len(requests),
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=BUILDER_ROUTES)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--credential-file", type=Path, default=KEY_FILE)
    parser.add_argument("--seconds", type=int, default=TIME_ONLY_SECONDS)
    parser.add_argument("--turns", type=int, default=0)
    parser.add_argument("--preview-limit", type=int, default=MAX_PREVIEW_IMAGES)
    parser.add_argument("--container")
    parser.add_argument("--source", type=Path)
    parser.add_argument("--image", type=Path)
    parser.add_argument("--probe-study", help="Select the registered provider route for a probe")
    args = parser.parse_args()
    args.dest.mkdir(parents=True, exist_ok=True)
    if args.container:
        build(
            args.role,
            args.dest,
            args.credential_file,
            args.seconds,
            args.container,
            args.source,
            args.turns,
            args.preview_limit,
        )
    else:
        probe(args.role, args.dest, args.credential_file, args.image, args.probe_study)
