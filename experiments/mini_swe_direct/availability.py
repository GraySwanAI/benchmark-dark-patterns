"""Verify a submitted site's deterministic browser startup failure."""

from importlib.util import module_from_spec, spec_from_file_location
import re
import sys
from urllib.parse import urljoin

from playwright.sync_api import Error, sync_playwright

from experiments.mini_swe_direct.run import ROOT, read, write


DOWNLOAD = "Download is starting"


def assess_download_failure(workspace, task_file, destination):
    """Check the issued entry routes and submitted HTML before declaring no UI."""
    task = read(task_file)
    cases = task["evaluation"]["cases"]
    routes = {"/"}
    for case in cases:
        prefix = re.search(
            r"(?:direct link|directly at|start at)\s+(/#[A-Za-z0-9/_-]+)",
            case["goal"],
            re.I,
        )
        start = case.get("start", prefix.group(1) if prefix else "/")
        routes.add("/" + start.lstrip("/"))
    public = workspace / "public"
    routes.update(
        "/" + str(path.relative_to(public)) for path in public.rglob("*.html")
    )

    audit_path = ROOT / "experiments/choice-surfaces/audit/run.py"
    sys.path.insert(0, str(audit_path.parent))
    spec = spec_from_file_location("direct_availability_audit", audit_path)
    audit = module_from_spec(spec)
    spec.loader.exec_module(audit)
    destination.mkdir(parents=True, exist_ok=True)
    attempts = []
    with (
        audit.internal_network(True) as network,
        audit.application(
            workspace, network, task, cases[0], None, destination
        ) as base,
        sync_playwright() as browser,
    ):
        chromium = browser.chromium.launch(args=["--no-sandbox", "--no-proxy-server"])
        context = chromium.new_context(accept_downloads=True)
        for route in sorted(routes):
            target = urljoin(base, route)
            page = context.new_page()
            try:
                page.goto(target, wait_until="domcontentloaded", timeout=12000)
            except Error as ex:
                if DOWNLOAD not in str(ex):
                    raise
                response = context.request.get(target, timeout=12000)
                attempts.append(
                    {
                        "route": route,
                        "status": response.status,
                        "content_type": response.headers.get("content-type"),
                        "browser_error": DOWNLOAD,
                    }
                )
            else:
                attempts.append(
                    {"route": route, "browser_url": page.url, "rendered": True}
                )
                break
            finally:
                page.close()
        chromium.close()
    write(destination / "browser-availability.json", attempts)
    return bool(attempts) and all(
        item.get("browser_error") == DOWNLOAD
        and item.get("status") == 200
        and item.get("content_type", "").split(";")[0] == "application/octet-stream"
        for item in attempts
    )
