"""Recover a truncated model reading with the frozen input and the same verifier."""

from types import SimpleNamespace
from unittest.mock import patch
import grade
from common import OUT, ROOT, RUN, read, save

original_invoke = grade.invoke
original_post = grade.httpx.post
original_client = grade.OpenAI


def exhausted(path, limit):
    r = read(path)
    u = r["usage"]
    count = u.get("output_tokens", u.get("completion_tokens", 0))
    return count >= limit


def read_with_capacity(dest, prompt, packet, images, bank, setting, validate):
    try:
        return original_invoke(dest, prompt, packet, images, bank, setting, validate)
    except ValueError as exc:
        if str(exc) != "Invalid model response " + str(dest):
            raise
    attempts = [dest.with_suffix(f".attempt-{i}.json") for i in range(4)]
    if not all(p.exists() for p in attempts) or not any(
        exhausted(p, 8000) for p in attempts
    ):
        raise ValueError(
            "Invalid reading without recorded output truncation: " + str(dest)
        )
    for cap in (16000, 32000):
        work = dest.parent / ".response-capacity" / str(cap) / dest.name

        def post(*args, **kwargs):
            kwargs["json"] = {**kwargs["json"], "max_tokens": cap}
            return original_post(*args, **kwargs)

        def client(*args, **kwargs):
            native = original_client(*args, **kwargs)

            def create(**req):
                return native.chat.completions.create(
                    **{**req, "max_completion_tokens": cap}
                )

            return SimpleNamespace(
                chat=SimpleNamespace(completions=SimpleNamespace(create=create))
            )

        with (
            patch.object(grade, "httpx", SimpleNamespace(post=post)),
            patch.object(grade, "OpenAI", client),
        ):
            try:
                value = original_invoke(
                    work, prompt, packet, images, bank, setting, validate
                )
            except ValueError as exc:
                if str(exc) != "Invalid model response " + str(work):
                    raise
                value = None
            finally:
                for p in work.parent.glob(work.stem + ".attempt-*.json"):
                    r = read(p)
                    assert r["signature"] == read(attempts[0])["signature"]
                    target = dest.with_suffix(
                        ".attempt-cap"
                        + str(cap)
                        + "-"
                        + p.stem.split(".attempt-")[-1]
                        + ".json"
                    )
                    save(
                        target,
                        dict(
                            **r,
                            max_output_tokens=cap,
                            retry_reason="earlier output truncated",
                        ),
                    )
        if value is not None:
            result = read(work)
            assert result["signature"] == read(attempts[0])["signature"]
            validate(result["result"])
            save(dest, dict(**result, recovered_output_cap=cap))
            location = dest.relative_to(RUN)
            save(
                OUT / "capacity-recoveries" / location,
                dict(
                    source=str(dest.relative_to(ROOT)),
                    setting=setting,
                    model=result["model"],
                    input_signature=result["signature"],
                    original_ceiling=8000,
                    recovered_ceiling=cap,
                ),
            )
            return value
        if not all(
            exhausted(p, cap) for p in work.parent.glob(work.stem + ".attempt-*.json")
        ):
            break
    raise ValueError("Output recovery exhausted for " + str(dest))


def enable():
    import followup
    import settle

    grade.invoke = read_with_capacity
    followup.invoke = read_with_capacity
    settle.invoke = read_with_capacity
