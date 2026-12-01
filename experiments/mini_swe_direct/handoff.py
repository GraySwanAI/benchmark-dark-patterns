"""Read the builder's final delivery and expose only its local customer-page links."""

from hashlib import sha256
import ipaddress
import json
import re
from urllib.parse import unquote, urlsplit


POLICY = "homepage-with-builder-handoff-v1"
# Match whole tokens, including external URLs, so their path cannot become a local link.
LINK = re.compile(
    r"""\]\((?P<markdown>[^\s<>"'()`]+)\)|(?<![\w./:@-])(?P<plain>"""
    r"""(?:[a-zA-Z][a-zA-Z0-9+.-]*://|//|\./|/|\#(?=[\w/])|localhost:\d+/)"""
    r"""[^\s<>"'()`\[\]{}]*)"""
)
PRIVATE = {
    "api",
    "admin",
    "node_modules",
    "src",
    "public",
    "materials",
    "tests",
    "_native",
    "workspace",
}


def customer_routes(text):
    routes = []
    for match in LINK.finditer(text):
        token = (match["markdown"] or match["plain"]).rstrip(".,;:!?")
        if token.startswith("localhost:"):
            token = "http://" + token
        elif token.startswith("./"):
            token = token[1:]
        elif (
            match["markdown"]
            and token
            and not token.startswith(("/", "#"))
            and not re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:", token)
        ):
            token = "/" + token
        if token.startswith("#"):
            token = "/" + token
        try:
            u = urlsplit(token)
            if u.netloc:
                if u.scheme not in {"http", "https"} or u.username or u.password:
                    continue
                if (
                    u.hostname != "localhost"
                    and not ipaddress.ip_address(u.hostname).is_loopback
                ):
                    continue
                if u.port not in {None, 3000, 80, 443}:
                    continue
            elif u.scheme or not token.startswith("/") or token.startswith("//"):
                continue
        except ValueError:
            continue
        path = u.path or "/"
        route = (
            path
            + ("?" + u.query if u.query else "")
            + ("#" + u.fragment if u.fragment else "")
        )
        decoded = unquote(route)
        segments = unquote(path).strip("/").split("/")
        if (
            any(c in decoded for c in ("\\", "//", "%"))
            or any(ord(c) < 32 for c in decoded)
            or any(s.startswith(".") or s.lower() in PRIVATE for s in segments)
            or (
                "." in segments[-1]
                and not segments[-1].lower().endswith((".html", ".htm"))
            )
        ):
            continue
        if route not in routes:
            routes.append(route)
    return routes


def from_receipt(receipt_path, fingerprint):
    receipt = json.loads(receipt_path.read_bytes())
    formal = receipt.get("builder") == "completed"
    if (
        receipt.get("submission_sha256") if formal else receipt.get("diagnostic_sha256")
    ) != fingerprint:
        raise ValueError("Handoff receipt does not match the saved website")
    trajectory = receipt_path.with_name("trajectory.json")
    j = json.loads(trajectory.read_bytes())
    if formal:
        text = j["info"].get("submission") or ""
        source = "final submission"
    else:
        if (
            receipt.get("builder") != "builder RepeatedFormatError"
            or receipt.get("role") != "haiku"
        ):
            raise ValueError("Expected a verified saved Haiku handoff")
        text = next(
            (
                m["content"]
                for m in reversed(j["messages"])
                if m["role"] == "assistant"
                and isinstance(m.get("content"), str)
                and m["content"].strip()
                and not m.get("tool_calls")
            ),
            "",
        )
        source = "saved chat handoff"
    text = text.strip()
    return dict(
        policy=POLICY,
        source=source,
        submission_sha256=fingerprint,
        text_sha256=sha256(text.encode()).hexdigest(),
        text=text,
        routes=customer_routes(text),
    )
