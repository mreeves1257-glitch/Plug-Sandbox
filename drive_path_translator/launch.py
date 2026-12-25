"""Stage explicitly mapped Drive folders, then launch an existing Composer command."""
import json
import os
from pathlib import Path
import sys
import tempfile
from drive_path_translator import stage_resource

def main():
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python launch.py <existing command> [arguments...]")
    mapping = json.loads(os.environ["AI_COMP_DRIVE_RESOURCE_MAP"])
    if not isinstance(mapping, dict) or not mapping:
        raise SystemExit("A nonempty resource ID to Drive folder ID map is required")
    cache = Path(tempfile.mkdtemp(prefix="composer-drive-bank-"))
    for resource_id, folder_id in mapping.items():
        stage_resource(resource_id, folder_id, cache)
    os.environ["AI_COMP_RESOURCE_BANK"] = str(cache)
    os.execvp(sys.argv[1], sys.argv[1:])

if __name__ == "__main__":
    main()
