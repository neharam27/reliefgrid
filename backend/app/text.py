"""Text that cannot be stored.

Postgres refuses a NUL character, and half of a surrogate pair (an emoji cut in two) cannot
be written as UTF-8. A report for help is cleaned and kept. Anywhere else the request is
refused with a clear error (see `errors.py`).
"""

import re
from typing import Any

_UNSTORABLE = re.compile("[\x00\ud800-\udfff]")


def storable(text: str) -> str:
    return _UNSTORABLE.sub("", text)


def storable_fields(data: Any) -> Any:
    """For a flat request body: cleans each text value. Other values are left to validation."""
    if not isinstance(data, dict):
        return data
    return {
        key: storable(value) if isinstance(value, str) else value for key, value in data.items()
    }
