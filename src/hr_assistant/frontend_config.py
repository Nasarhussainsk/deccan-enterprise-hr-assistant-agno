import os
from collections.abc import Mapping


DEFAULT_API_URL = "http://127.0.0.1:8000"


def get_api_url(environ: Mapping[str, str] | None = None) -> str:
    """Return the configured API URL or the local development default."""
    source = os.environ if environ is None else environ
    return source.get("API_URL", DEFAULT_API_URL)
