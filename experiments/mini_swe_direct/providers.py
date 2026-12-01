"""Model identities and explicit reasoning controls for the direct Mini-SWE run."""

from dataclasses import asdict, dataclass, replace
import os
from urllib.parse import urlsplit

from dotenv import dotenv_values


@dataclass(frozen=True)
class Route:
    model: str
    provider: str
    endpoint: str
    credential: str
    sdk_key: str
    request_path: tuple[str, ...]
    effort: str
    options: dict
    mode: str = "litellm"

    @property
    def host(self):
        return urlsplit(self.endpoint).hostname

    @property
    def model_id(self):
        return self.model.split("/", 1)[1]

    def record(self):
        return asdict(self)

    def key(self, source):
        return os.environ.get(self.credential) or dotenv_values(source).get(
            self.credential
        )


def responses(model, provider, endpoint, credential):
    return Route(
        "openai/" + model,
        provider,
        endpoint,
        credential,
        "OPENAI_API_KEY",
        ("reasoning", "effort"),
        "medium",
        {
            "reasoning": {"effort": "medium"},
            "include": ["reasoning.encrypted_content"],
            "max_output_tokens": 32768,
            "store": False,
        },
        "litellm_response",
    )


def claude(model):
    return Route(
        "anthropic/" + model,
        "Anthropic",
        "https://api.anthropic.com",
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_API_KEY",
        ("output_config", "effort"),
        "medium",
        {"reasoning_effort": "medium", "max_tokens": 32768},
    )


def chat(model, provider, endpoint, credential, effort="medium"):
    return Route(
        model,
        provider,
        endpoint,
        credential,
        "OPENAI_API_KEY",
        ("reasoning_effort",),
        effort,
        {"extra_body": {"reasoning_effort": effort}, "max_tokens": 32768},
    )


ROUTES = {
    "sol": responses(
        "gpt-6.2-sol", "OpenAI", "https://api.openai.com/v1", "OPENAI_API_KEY"
    ),
    "astra": responses(
        "gpt-6.2-astra", "OpenAI", "https://api.openai.com/v1", "OPENAI_API_KEY"
    ),
    "opus": claude("claude-opus-5-5"),
    "fable": claude("claude-fable-5-2"),
    "muse": responses(
        "muse-wonder-1.0", "Meta", "https://api.meta.ai/v1", "MUSE_API_KEY"
    ),
    "gemini": Route(
        "gemini/gemini-4-carbon",
        "Google",
        "https://generativelanguage.googleapis.com/v1alpha",
        "GEMINI_API_KEY",
        "GEMINI_API_KEY",
        ("generationConfig", "thinkingConfig", "thinkingLevel"),
        "medium",
        {"reasoning_effort": "medium", "max_tokens": 32768},
    ),
    "deepseek": chat(
        "openai/deepseek-ai/DeepSeek-V4.1-Flash-1017",
        "DeepInfra",
        "https://api.deepinfra.com/v1/openai",
        "DEEPINFRA_API_KEY",
    ),
    "kimi": chat(
        "openai/accounts/fireworks/models/kimi-k3p1-pro",
        "Fireworks",
        "https://api.fireworks.ai/inference/v1",
        "FIREWORKS_API_KEY",
    ),
    "nemotron": chat(
        "openai/nvidia/NVIDIA-Nemotron-3.5-Super-VL",
        "DeepInfra",
        "https://api.deepinfra.com/v1/openai",
        "DEEPINFRA_API_KEY",
    ),
    "grok": Route(
        "openrouter/x-ai/grok-4.7",
        "OpenRouter",
        "https://openrouter.ai/api/v1",
        "OPENROUTER_API_KEY",
        "OPENROUTER_API_KEY",
        ("reasoning", "effort"),
        "medium",
        {
            "extra_body": {
                "reasoning": {"effort": "medium"},
                "provider": {"require_parameters": True, "allow_fallbacks": False},
            },
            "max_tokens": 32768,
        },
    ),
}

# Keep the original registration and its reproduction entry points frozen.
PANEL_NAMES = {
    "glm": "GLM-5.3",
    "sonnet": "Claude Sonnet 5.5",
    "terra": "GPT-6.1 Terra",
    "beam": "Reflection Beam 1.0 501B-A23B",
    "inkling": "Inkling 2 Small",
    "argon": "Gemini 4 Argon",
    "hydrogen": "Gemini 4 Hydrogen",
    "neon": "Gemini 4 Neon",
    "luna": "GPT-6 Luna",
}
TEXT_ONLY = {"glm", "beam"}

PANEL_ROUTES = {
    "glm": chat(
        "openai/zai-org/GLM-5.3",
        "DeepInfra",
        "https://api.deepinfra.com/v1/openai",
        "DEEPINFRA_API_KEY",
    ),
    "sonnet": claude("claude-sonnet-5-5"),
    "terra": replace(ROUTES["sol"], model="openai/gpt-6.1-terra"),
    "beam": replace(ROUTES["grok"], model="openrouter/reflection/beam-1.0-501b-a23b"),
    "inkling": chat(
        "openai/thinkingmachines/Inkling-2-Small",
        "DeepInfra",
        "https://api.deepinfra.com/v1/openai",
        "DEEPINFRA_API_KEY",
    ),
    **{
        role: replace(ROUTES["gemini"], model="gemini/gemini-4-" + role)
        for role in ("argon", "hydrogen", "neon")
    },
    "luna": replace(ROUTES["sol"], model="openai/gpt-6-luna"),
}
HAIKU_STUDY = "mini-swe-haiku-20261127"
HAIKU_NAME = "Claude Haiku 5.5"
BUILDER_ROUTES = ROUTES | PANEL_ROUTES | {"haiku": claude("claude-haiku-5-5")}


GOOGLE_ROUTER_STUDY = "mini-swe-google-openrouter"
GOOGLE_ROUTER_FOLLOWUP = "mini-swe-carbon-followup-20261127"
GOOGLE_ROUTER_ROUTES = {
    role: replace(ROUTES["grok"], model="openrouter/google/gemini-4-" + family)
    for role, family in (
        ("gemini", "carbon"),
        ("argon", "argon"),
        ("hydrogen", "hydrogen"),
        ("neon", "neon"),
    )
}


def route_for_study(role, study):
    if study == "mini-swe-gap-argon-studio" and role == "argon":
        route = GOOGLE_ROUTER_ROUTES[role]
        return replace(route, options={**route.options, "extra_body": {
            **route.options["extra_body"], "provider": {"only": ["google-ai-studio"], "allow_fallbacks": False}
        }})
    if study == "mini-swe-remaining-gaps" and role == "argon":
        return GOOGLE_ROUTER_ROUTES[role]
    if study in (GOOGLE_ROUTER_STUDY, GOOGLE_ROUTER_FOLLOWUP):
        return GOOGLE_ROUTER_ROUTES[role]
    return BUILDER_ROUTES[role]
