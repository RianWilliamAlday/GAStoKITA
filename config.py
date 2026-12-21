import os

DEFAULT_API_URL = "http://127.0.0.1:8000"
PREF_KEY = "gastokita.api_url"

_api_url = os.getenv("API_URL", DEFAULT_API_URL)

def normalize_url(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    if url and not url.startswith(("http://", "https://")):
        url = "http://" + url
    return url

def get_api_url() -> str:
    return _api_url

def set_api_url(url: str) -> str:
    global _api_url
    url = normalize_url(url)
    if url:
        _api_url = url
    return _api_url