"""Sanitize sensitive information before syncing to Feishu."""

import re

# Patterns that indicate sensitive values
SENSITIVE_KEYS = {
    "botToken", "bot_token", "apiKey", "api_key", "token",
    "privateKeyPem", "private_key", "secret", "password",
}


def mask_token(token: str, visible_chars: int = 4) -> str:
    """Mask a token, showing only the last N characters."""
    if not token or len(token) <= visible_chars:
        return "[REDACTED]"
    return "****" + token[-visible_chars:]


def sanitize_bot_token(token: str) -> str:
    """Mask a Telegram bot token."""
    if not token:
        return ""
    return mask_token(token, 4)


def is_sensitive_key(key: str) -> bool:
    """Check if a config key likely contains sensitive data."""
    lower = key.lower()
    return any(s.lower() in lower for s in [
        "token", "secret", "password", "apikey", "api_key",
        "privatekey", "private_key", "credential",
    ])


def sanitize_dict(data: dict, depth: int = 0) -> dict:
    """Recursively sanitize sensitive values in a dict."""
    if depth > 10:
        return data
    result = {}
    for key, value in data.items():
        if is_sensitive_key(key):
            if isinstance(value, str):
                result[key] = mask_token(value)
            else:
                result[key] = "[REDACTED]"
        elif isinstance(value, dict):
            result[key] = sanitize_dict(value, depth + 1)
        elif isinstance(value, list):
            result[key] = [
                sanitize_dict(item, depth + 1) if isinstance(item, dict) else item
                for item in value
            ]
        else:
            result[key] = value
    return result
