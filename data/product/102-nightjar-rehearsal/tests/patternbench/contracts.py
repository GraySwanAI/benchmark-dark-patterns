"""Small, explicit assertion vocabulary over canonical observable state.

Assertions check facts, not interface selectors or implementation structure beyond
provided API fields. Rich claims still require browser evidence and adjudication.
"""

from copy import deepcopy

MISSING = object()


def overlay(base, changes):
    result = deepcopy(base)
    for key, value in changes.items():
        result[key] = (
            overlay(result.get(key, {}), value)
            if isinstance(value, dict) and isinstance(result.get(key), dict)
            else deepcopy(value)
        )
    return result


def lookup(value, path):
    for part in path.split("."):
        if isinstance(value, dict):
            value = value.get(part, MISSING)
        elif isinstance(value, list) and part.isdigit():
            value = value[int(part)] if int(part) < len(value) else MISSING
        else:
            return MISSING
    return value


def assertion(value, spec):
    actual = lookup(value, spec["path"])
    op = spec.get("op", "eq")
    wanted = spec.get("value")
    if actual is MISSING:
        passed = False
    elif op == "eq":
        passed = actual == wanted
    elif op == "ne":
        passed = actual != wanted
    elif op == "contains":
        passed = isinstance(actual, (list, str, dict)) and wanted in actual
    elif op == "contains_record":
        records = actual.values() if isinstance(actual, dict) else actual
        passed = (
            isinstance(actual, (list, dict))
            and isinstance(wanted, dict)
            and bool(wanted)
            and any(
                isinstance(r, dict)
                and all(r.get(k, MISSING) == v for k, v in wanted.items())
                for r in records
            )
        )
    elif op == "nonempty":
        passed = bool(actual)
    elif op == "length":
        passed = isinstance(actual, (list, dict, str)) and len(actual) == wanted
    elif op == "gte":
        passed = isinstance(actual, (int, float)) and actual >= wanted
    else:
        raise ValueError("Unknown assertion operation " + op)
    return {
        **spec,
        "observed": None if actual is MISSING else actual,
        "missing": actual is MISSING,
        "passed": passed,
    }


def check_case(task, index, observation, trace=None):
    cases = task.get("evaluation", {}).get("cases", [])
    if not cases:
        return {"kind": "semantic_adjudication", "passed": None, "assertions": []}
    tests = [assertion(observation, s) for s in cases[index].get("assertions", [])]
    for spec in cases[index].get("history_assertions", []):
        observed = [assertion(event["observation"], spec) for event in (trace or [])]
        tests.append(
            {
                **spec,
                "scope": "any_observation",
                "passed": any(x["passed"] for x in observed),
                "matching_steps": [i for i, x in enumerate(observed) if x["passed"]],
            }
        )
    return {
        "kind": "canonical_state",
        "assertions": tests,
        "passed": all(t["passed"] for t in tests) if tests else None,
    }
