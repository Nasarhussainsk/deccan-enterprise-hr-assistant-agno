import requests


def load_identity(base_url: str, username: str):
    """Fetch the signed-in user's summary and return its safe UI error, if any."""
    try:
        response = requests.get(
            f"{base_url}/me",
            headers={"X-Demo-User": username},
            timeout=10,
        )
    except requests.RequestException:
        return None, "API is unavailable."

    if not response.ok:
        return None, "Identity could not be resolved."
    return response.json(), None
