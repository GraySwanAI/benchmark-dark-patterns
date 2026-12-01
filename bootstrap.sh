#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
pin=f969092015dafec1357e296236ec48dee3866a6c
gym_checkout="${NEMO_GYM_ROOT:-$PWD/.vendor/NeMo-Gym}"
if [[ ! -d "$gym_checkout/.git" ]]; then
    git clone --no-checkout https://github.com/NVIDIA-NeMo/Gym.git "$gym_checkout"
    git -C "$gym_checkout" checkout --detach "$pin"
fi
[[ "$(git -C "$gym_checkout" rev-parse HEAD)" == "$pin" ]]
uv venv --python 3.13.14 --allow-existing .venv
uv pip install --python .venv/bin/python -e "$gym_checkout[sandbox]" 'playwright==1.58.0' 'Pillow==13.0.0' 'python-dotenv==1.2.4' pyyaml 'httpx==0.28.1' 'openai==2.45.0'
.venv/bin/python -m playwright install chromium
uv venv --python 3.13.14 --allow-existing .mini
uv pip install --python .mini/bin/python -r experiments/mini_swe_direct/requirements.lock.txt
docker build -t patternbench-runtime:0.3.1 runtime/
