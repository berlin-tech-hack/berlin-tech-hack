"""Request checks for the local staff HTTP API, free of the web framework so tests can run them directly."""
import json
import os


def allowed_origins():
    return {value.strip() for value in os.getenv(
        'ARBIO_UI_ORIGINS', 'http://127.0.0.1:5173,http://localhost:5173'
    ).split(',') if value.strip()}


def foreign_origin(method, origin):
    """A browser POST from another site. Local callers such as the voice worker send no Origin at all."""
    # The local-host check alone does not stop CSRF: any page the staff member opens can POST to 127.0.0.1.
    return method == 'POST' and bool(origin) and origin not in allowed_origins()


def json_object(raw):
    """The request body as a JSON object, an empty body as {}, or None when it is anything else."""
    if not raw or not raw.strip():
        return {}
    try:
        body = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return None
    return body if isinstance(body, dict) else None
