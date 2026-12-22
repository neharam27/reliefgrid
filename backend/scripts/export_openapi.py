"""Writes the API description the frontend's types are generated from.

uv run python -m scripts.export_openapi ../frontend/openapi.json
"""

import json
import sys
from pathlib import Path

from app.config import Settings
from app.main import create_app


def openapi_document() -> str:
    # Nothing connects, so placeholder settings are enough and no .env is needed. Demo mode, so
    # that the routes only it mounts are described too.
    app = create_app(Settings(_env_file=None, demo_mode=True))
    return json.dumps(app.openapi(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "../frontend/openapi.json")
    target.write_text(openapi_document(), encoding="utf-8", newline="\n")
