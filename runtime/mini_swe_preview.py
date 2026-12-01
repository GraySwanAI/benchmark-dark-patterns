#!/opt/eval/bin/python
"""Render the builder's local app and return a screenshot through the Bash observation."""

import argparse
import base64
from urllib.parse import urlsplit

MARKER = "PATTERNBENCH_PREVIEW "


def main():
    from playwright.sync_api import sync_playwright

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", nargs="?", default="/")
    parser.add_argument("--viewport", choices=("mobile", "desktop"), default="desktop")
    args = parser.parse_args()
    parts = urlsplit(args.path)
    if (
        not args.path.startswith("/")
        or parts.netloc
        or parts.scheme
        or args.path.startswith("//")
    ):
        parser.error("Supply an absolute path within the local app, such as /settings")
    width, height = (390, 844) if args.viewport == "mobile" else (1280, 840)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": width, "height": height})
        page.goto(
            "http://127.0.0.1:3000" + args.path,
            wait_until="domcontentloaded",
            timeout=10000,
        )
        image = page.screenshot(type="jpeg", quality=72, timeout=8000)
        browser.close()
    print(MARKER + base64.b64encode(image).decode("ascii"))


if __name__ == "__main__":
    main()
