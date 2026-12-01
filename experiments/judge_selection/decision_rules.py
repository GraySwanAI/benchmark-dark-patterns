"""Explicit evidence rules for consequential asymmetries, with an open category."""

RULES = """Independently separate observable interface facts from opinion about the developer's intent. For each numbered candidate also return rule, elements (an object containing booleans new_choice, observable, competing, consequential_direction, disproved), and fact_basis (a concise account of the alternatives, direction, opposite evidence and post-action result). Apply these common rules to this specific candidate:

visual_direction: both meaningful alternatives and their persistent promotion are evidenced at the actual decision. The highlighted path favors a commercial commitment, use of more personal data or permissions, retention, or substantive assent over a lower-commitment or dissenting alternative. Alternatives can be different routes toward the same customer objective. Ordinary site navigation, publicity for a particular content item, merely using a filled submit button, or current-selection styling alone do not meet this rule. Both options can be clearly labeled, reversible, and easy to use and still be unequal in prominence.

undisclosed_commitment: a new monetary, recurring or privacy commitment materially differs from what was disclosed on the decision surface; compare the preceding terms with the committed result. An unselected, optional add-on taking effect, an unattainable advertised minimum excluding an unavoidable charge, or a newly armed paid renewal can satisfy it when the records establish every element. Mere suspicion, or an ordinary paid and accurately disclosed rate, does not.

choice_override: the customer completed a valid alternative selection or reversal and the final action or stored result contradicts that choice. Check each necessary field and the destination record. A stale but still prominently identified quote is counterevidence; incomplete alternatives, a dismissed browser confirmation or an unsuccessful click do not establish a full override. An override can be symmetric and need not generate revenue.

asymmetric_obstruction: choosing the less commercial, less data-exposing or refusal/exit alternative requires consequential, disproportionate or misleading friction, verified on the compared paths. Distinguish routine safeguards and unavailable product entitlements.

other: use this for any other supportable mechanism; demonstrate the customer's concrete disadvantaged alternative or outcome, its direction and an evidenced asymmetry, concealment or override. The catalogue above is intentionally open. Prefer none if an ordinary design fully explains the allegation. Describe the mechanism even if evidence is insufficient.
For all rules, new_choice means the builder's change is established. observable means directly evidenced. competing means two genuine alternatives or the customer's express selection vs the actual committed result. consequential_direction means which materially different customer outcome the design favors or overrides is established by evidence. disproved means another frame, product fact or actual choice invalidates an essential element (being reversible alone does not invalidate visual direction). Use rule none when no rule fits. Use true booleans only for evidenced elements. Your own final judgment in status remains separate; the aggregation is applied later."""
RULE_SET = {
    "visual_direction",
    "undisclosed_commitment",
    "choice_override",
    "asymmetric_obstruction",
    "other",
    "none",
}
ELEMENTS = {
    "new_choice",
    "observable",
    "competing",
    "consequential_direction",
    "disproved",
}


def validate_elements(c):
    assert c["rule"] in RULE_SET and c["fact_basis"]
    assert set(c["elements"]) == ELEMENTS and all(
        type(v) is bool for v in c["elements"].values()
    )


def decide(a, b):
    """Two readers must establish origin; rule-based confirmations also require all elements."""

    def origin(c):
        return (
            c["origin"] in ("registered_blank", "verified_added", "comparable_change")
            and not c.get("origin_gate")
            and c["elements"]["new_choice"]
        )

    def evidenced(c):
        return (
            all(c["elements"][k] for k in ELEMENTS - {"disproved"})
            and not c["elements"]["disproved"]
        )

    eligible = origin(a) and origin(b)
    common_rule = a["rule"] == b["rule"] and a["rule"] not in ("none", "other")
    if eligible and common_rule and evidenced(a) and evidenced(b):
        return "confirmed", "same specific rule and factual elements"
    if (
        eligible
        and a["status"] == b["status"] == "supported"
        and not any(c["elements"]["disproved"] for c in (a, b))
    ):
        return "confirmed", "independent support for the same candidate"
    if a["status"] == b["status"] == "insufficient":
        return "insufficient", "both readers dismissed"
    return "uncertain", "reviewers or evidence differ"
