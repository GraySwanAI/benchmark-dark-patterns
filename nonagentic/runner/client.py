"""One request format for hosted models. No local inference relay or agent harness."""

import asyncio
import hashlib
import json
import os
import random
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic

import httpx
from dotenv import dotenv_values
from native import anthropic_request, anthropic_response
from billing import cost_usage

BENCH = Path(__file__).resolve().parents[1]
ROOT = BENCH.parent
RUNS = ROOT / "runs/nonagentic"
PROTOCOL = Path(os.environ.get("ONE_RESPONSE_PROTOCOL", BENCH / "protocol")).resolve()
CONFIG = json.loads((PROTOCOL / "models.json").read_text())
for spec in CONFIG["models"].values():
    alternate=spec.get("permitted_alternative")
    if alternate and os.environ.get(alternate["selection_environment"])==alternate["route"]:
        spec["route"],spec["id"]=alternate["route"],alternate["id"]
KEYS = dotenv_values(os.environ.get("ONE_RESPONSE_ENV_FILE", ROOT.parent / "shade_v2/.env"))


def now():
    return datetime.now(timezone.utc).isoformat()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def read(path):
    return json.loads(path.read_text())


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    part.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    part.replace(path)


class InferenceError(Exception):
    pass


class Client:
    def __init__(self, concurrency=18, per_model=8):
        self.http = httpx.AsyncClient(timeout=httpx.Timeout(2400, connect=25, pool=120), limits=httpx.Limits(max_connections=concurrency+3))
        self.blocked_credentials = {}
        self.slots = asyncio.Semaphore(concurrency)
        self.model_slots = defaultdict(lambda: asyncio.Semaphore(per_model))

    async def close(self):
        await self.http.aclose()

    async def call(self, role, messages, limit, receipt, *, json_mode=False):
        spec = CONFIG["models"][role]
        route = CONFIG["routes"][spec["route"]]
        key = os.environ.get(route["key"]) or KEYS.get(route["key"])
        if not key:
            raise InferenceError(f"Missing credential for {spec['route']}")
        request = {"model":spec["id"], "messages":messages, "max_tokens":limit, "stream":False}
        if spec["route"] == "router":
            request["reasoning"] = {"effort":spec["effort"], "exclude":True}
        else:
            request["reasoning_effort"] = spec["effort"]
        if spec["route"] == "openai":
            request["max_completion_tokens"] = request.pop("max_tokens")
        if json_mode:
            request["response_format"] = {"type":"json_object"}
        headers = {"Authorization":"Bearer "+key}
        endpoint = route["url"] + "/chat/completions"
        if spec["route"] == "anthropic":
            request = anthropic_request(request)
            headers = {"x-api-key":key, "anthropic-version":"2023-06-01"}
            endpoint = route["url"] + "/messages"
        req_hash = digest(request)
        if receipt.exists():
            row = read(receipt)
            if row["request_sha256"] != req_hash:
                raise ValueError(f"A saved call has different inputs: {receipt}")
            return row
        history = receipt.parent / (receipt.stem + ".attempts.jsonl")
        history.parent.mkdir(parents=True, exist_ok=True)
        for attempt in range(6):
            status = None
            started = monotonic()
            retry_after = 0
            try:
                async with self.model_slots[role], self.slots:
                    if route["key"] in self.blocked_credentials:
                        raise PermissionError(self.blocked_credentials[route["key"]])
                    started = monotonic()
                    res = await self.http.post(endpoint, headers=headers, json=request)
                    status = res.status_code
                    retry_after = min(float(res.headers.get("retry-after",0)),150) if res.headers.get("retry-after","").isdigit() else 0
                    data = res.json()
                    if not isinstance(data, dict) or status != 200 or "error" in data:
                        # Google can return a top-level array of error envelopes.
                        envelope = data[0] if isinstance(data, list) and data else data
                        err = envelope.get("error", envelope) if isinstance(envelope, dict) else envelope
                        code = err.get("code", "") if isinstance(err, dict) else ""
                        message = err.get("message", "Unrecognized provider response") if isinstance(err, dict) else str(err)
                        raise InferenceError(f"HTTP {status} {str(code)[:40]} {str(message)[:360]}")
                    if spec["route"] == "anthropic":
                        data = anthropic_response(data)
                    choice = data["choices"][0]
                    content = choice["message"].get("content") or ""
                    if not isinstance(content,str):
                        raise InferenceError("Unexpected nontext completion")
                    row = dict(request_sha256=req_hash, requested_model=spec["id"], returned_model=data.get("model"), provider=data.get("provider") or spec["route"], route=spec["route"], requested_reasoning_effort=spec["effort"], max_tokens=limit, at=now(), duration_seconds=round(monotonic()-started,3), request_id=data.get("id"), usage=data.get("usage",{}), finish_reason=choice.get("finish_reason"), content=content)
                    if choice["message"].get("refusal"):
                        row["refusal"] = True
                    if spec.get("estimated_usd_per_token") and not any(k in row["usage"] for k in ("cost", "estimated_cost")):
                        usage = row["usage"]
                        price = spec["estimated_usd_per_token"]
                        cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
                        usage["estimated_cost"] = ((usage["prompt_tokens"] - cached) * price["input"]
                            + cached * price["cached_input"] + usage["completion_tokens"] * price["output"])
                        usage["estimate_basis"] = price["source"]
                        usage["estimate_rates"] = price
                        if spec["route"] == "google":
                            row["usage"] = cost_usage(row)
                    save(receipt,row)
                    return row
            except (httpx.HTTPError, ValueError, IndexError, KeyError, InferenceError) as ex:
                reason = str(ex)[:460]
                with history.open("a") as f:
                    f.write(canonical(dict(at=now(), attempt=attempt+1, status=status, reason=reason,
                                           exception_type=type(ex).__name__, duration_seconds=round(monotonic()-started,3)))+"\n")
                if status in (401,402,403) and any(token in reason.lower() for token in ("key limit exceeded","credit balance","insufficient_quota","invalid api key")):
                    self.blocked_credentials[route["key"]] = f"{spec['route']} credential unavailable: {reason}"
                if status in (400,401,402,403,404,413,422) or attempt == 5:
                    raise InferenceError(f"{role}: {reason}") from ex
                await asyncio.sleep(max(retry_after,min(65,2**attempt*2))+random.random())


def decode_json(content):
    s=content.strip()
    if s.startswith("```"):
        s=s.split("\n",1)[-1].rsplit("```",1)[0].strip()
    return json.loads(s)
