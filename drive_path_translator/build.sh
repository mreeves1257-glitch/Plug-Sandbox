#!/usr/bin/env bash
set -euo pipefail
bash deploy_preserved_composer.sh
python -m pip install -r drive_path_translator/requirements.txt
