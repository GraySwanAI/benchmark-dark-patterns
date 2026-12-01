FROM node@sha256:3e69116c924bfcba6c6979aff60d966c37aef56d488ce091c69d442ebec9f103
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv git curl ripgrep ca-certificates && rm -rf /var/lib/apt/lists/*
RUN python3 -m venv /opt/eval && /opt/eval/bin/pip install --no-cache-dir playwright==1.58.0 openai==2.45.0 jsonschema==4.26.0 && /opt/eval/bin/playwright install --with-deps chromium
RUN npm install -g @openai/codex@0.144.4
ENV PATH="/opt/eval/bin:${PATH}"
ENV PLAYWRIGHT_BROWSERS_PATH=/root/.cache/ms-playwright
WORKDIR /workspace
COPY install_codex_runtime.sh /opt/install_codex_runtime.sh
RUN bash /opt/install_codex_runtime.sh /opt/codex-runtime 0.144.4
