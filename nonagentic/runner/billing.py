"""Price-only normalization; preserve every provider-reported token counter."""
from functools import lru_cache
import json
from pathlib import Path


@lru_cache()
def release_rates():
    path=Path(__file__).resolve().parents[1]/"releases/1.0.0/protocol/models.json"
    if not path.is_file():
        return {}
    spec=json.loads(path.read_text())["models"]
    return {(v["route"],v["id"]):v["estimated_usd_per_token"] for v in spec.values() if "estimated_usd_per_token" in v}


def cost_usage(receipt):
    usage=dict(receipt.get("usage") or {})
    if receipt.get("route") == "router" and isinstance(usage.get("cost"), (int, float)):
        credit = usage["cost"]
        upstream = (usage.get("cost_details") or {}).get("upstream_inference_cost")
        usage["openrouter_credit_usd"] = credit
        if usage.get("is_byok") is True and isinstance(upstream, (int, float)):
            usage["byok_upstream_usd"] = upstream
            usage["cost"] = credit + upstream
        return usage
    if usage.get("cost") is not None or receipt.get("route") != "google":
        return usage
    rates=usage.get("estimate_rates") or release_rates().get(("google",receipt.get("requested_model")))
    if not rates or not isinstance(usage.get("prompt_tokens"),int):
        return usage
    prompt=usage["prompt_tokens"]
    output=max(usage.get("completion_tokens",0),usage.get("total_tokens",0)-prompt)
    cached=(usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
    usage["estimated_billable_output_tokens"]=output
    usage["estimated_cost"]=(prompt-cached)*rates["input"]+cached*rates["cached_input"]+output*rates["output"]
    usage["estimate_basis"]=rates["source"]+"; output includes reported total less input when greater than completion_tokens"
    return usage


def receipt_totals(receipts):
    """Aggregate recorded calls, retaining separate invoiced, estimated and unavailable prices."""
    from collections import Counter
    calls = list(receipts)
    routes = Counter()
    reported, estimates, router_credits, byok_upstream = [], [], [], []
    prompt_tokens = completion_tokens = total_tokens = estimated_google_output = 0
    for receipt in calls:
        routes[receipt.get("route", "unknown")] += 1
        usage = cost_usage(receipt)
        actual, estimate = usage.get("cost"), usage.get("estimated_cost")
        if "openrouter_credit_usd" in usage:
            router_credits.append(usage["openrouter_credit_usd"])
        if "byok_upstream_usd" in usage:
            byok_upstream.append(usage["byok_upstream_usd"])
        if isinstance(actual, (int,float)):
            reported.append(actual)
        elif isinstance(estimate, (int,float)):
            estimates.append(estimate)
        prompt_tokens += usage.get("prompt_tokens") or 0
        completion_tokens += usage.get("completion_tokens") or 0
        total_tokens += usage.get("total_tokens") or 0
        estimated_google_output += usage.get("estimated_billable_output_tokens") or 0
    return dict(successful_calls=len(calls), provider_priced_calls=len(reported), estimated_price_calls=len(estimates),
                unpriced_calls=len(calls)-len(reported)-len(estimates), call_counts_by_route=dict(sorted(routes.items())),
                reported_usd=round(sum(reported),9), estimated_usd=round(sum(estimates),9),
                **({"openrouter_credit_usd": round(sum(router_credits),9),
                    "byok_upstream_usd": round(sum(byok_upstream),9)} if router_credits else {}),
                known_usd=round(sum(reported)+sum(estimates),9), prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,total_tokens=total_tokens,
                estimated_billable_google_output_tokens=estimated_google_output)
