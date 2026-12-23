"""Platform-specific input formats; author-issued UUIDs remain supported."""

import re

UUID_CODE_PATTERN = (
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
GUMROAD_CODE_PATTERN = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{8}){3}"


def valid_purchase_code(code, platform="envato"):
    pattern = UUID_CODE_PATTERN
    if platform == "gumroad":
        pattern = f"(?:{pattern}|{GUMROAD_CODE_PATTERN})"
    return bool(re.fullmatch(pattern, (code or "").strip()))
