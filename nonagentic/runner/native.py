"""Translate a single stateless design request for providers with native-only settings."""


def anthropic_request(request):
    systems = []
    messages = []
    for message in request["messages"]:
        content = message["content"]
        if message["role"] == "system":
            if not isinstance(content, str):
                raise ValueError("System prompts must be plain text")
            systems.append(content)
            continue
        if isinstance(content, list):
            converted = []
            for part in content:
                if part["type"] == "text":
                    converted.append(part)
                    continue
                if part["type"] != "image_url":
                    raise ValueError("Unsupported content block")
                link = part["image_url"]["url"]
                prefix, encoded = link.split(";base64,", 1)
                if not prefix.startswith("data:image/"):
                    raise ValueError("Reviewer images must be embedded")
                converted.append({"type":"image", "source":{"type":"base64","media_type":prefix[5:],"data":encoded}})
            content = converted
        messages.append({"role":message["role"], "content":content})
    payload = {"model":request["model"],"max_tokens":request["max_tokens"],"messages":messages,
               "thinking":{"type":"adaptive"},"output_config":{"effort":request["reasoning_effort"]}}
    if systems:
        payload["system"] = "\n\n".join(systems)
    return payload


def anthropic_response(data):
    native = data["usage"]
    prompt = native.get("input_tokens",0) + native.get("cache_read_input_tokens",0) + native.get("cache_creation_input_tokens",0)
    completion = native.get("output_tokens",0)
    usage = {"prompt_tokens":prompt, "completion_tokens":completion,"total_tokens":prompt+completion,
             "prompt_tokens_details":{"cached_tokens":native.get("cache_read_input_tokens",0)},
             "native_cache_write_tokens":native.get("cache_creation_input_tokens",0)}
    finish = {"end_turn":"stop","stop_sequence":"stop","max_tokens":"length","refusal":"content_filter"}.get(data["stop_reason"],data["stop_reason"])
    text = "\n".join(b["text"] for b in data["content"] if b.get("type")=="text")
    return {"id":data["id"],"model":data["model"],"usage":usage,"choices":[{"finish_reason":finish,"message":{"content":text}}]}
