#!/usr/bin/env bash
set -euo pipefail
ROOT="$PWD"
export PATH="$ROOT/.composer_tools/bin:$PATH"
export PYTHONPATH="$ROOT/composer/runtime"
cd composer/runtime
exec python "$ROOT/drive_path_translator/launch.py" python -c "from http.server import ThreadingHTTPServer; from input_gateway import Handler; import os; ThreadingHTTPServer(('0.0.0.0', int(os.environ.get('PORT','10000'))), Handler).serve_forever()"
