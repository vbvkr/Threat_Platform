
"""
THREATPLATFORM
Frontend API Client

Handles all communication between Streamlit and FastAPI.
"""

import os
from typing import Any

import requests


API_BASE_URL = os.getenv(
    "THREATSCOPE_API_URL",
    "http://127.0.0.1:8000"
).rstrip("/")

API_PREFIX = "/api"
TIMEOUT = (5, 120)


class APIError(Exception):
    """Raised when an API request fails."""


def _request(method: str, endpoint: str, **kwargs) -> Any:
    """Send an HTTP request and safely handle the response."""

    url = f"{API_BASE_URL}{API_PREFIX}{endpoint}"

    try:
        response = requests.request(
            method=method,
            url=url,
            timeout=kwargs.pop("timeout", TIMEOUT),
            **kwargs
        )

        if not response.ok:
            try:
                detail = response.json().get(
                    "detail",
                    response.text
                )
            except (ValueError, AttributeError):
                detail = response.text

            raise APIError(
                f"API error {response.status_code}: {detail}"
            )

        if response.status_code == 204:
            return None

        try:
            return response.json()
        except ValueError as exc:
            raise APIError(
                "The backend returned an invalid JSON response."
            ) from exc

    except requests.ConnectionError as exc:
        raise APIError(
            "Cannot connect to the ThreatPlatform backend. "
            "Start FastAPI at http://127.0.0.1:8000."
        ) from exc

    except requests.Timeout as exc:
        raise APIError(
            "The backend request timed out. "
            "Try again or use a smaller CSV."
        ) from exc

    except requests.RequestException as exc:
        raise APIError(f"Request failed: {exc}") from exc


def health_check() -> bool:
    """Check whether the FastAPI server is reachable."""

    try:
        response = requests.get(
            f"{API_BASE_URL}/",
            timeout=5
        )
        return response.status_code < 500
    except requests.RequestException:
        return False


def upload(file) -> dict:
    """Upload a CSV file for network traffic analysis."""

    if file is None:
        raise APIError("Select a CSV file first.")

    filename = getattr(file, "name", "network_traffic.csv")

    if not filename.lower().endswith(".csv"):
        raise APIError("Only CSV files are supported.")

    content = file.getvalue()

    if not content:
        raise APIError("The selected CSV file is empty.")

    files = {
        "file": (
            filename,
            content,
            "text/csv"
        )
    }

    result = _request(
        "POST",
        "/investigations",
        files=files
    )

    if not isinstance(result, dict):
        raise APIError("Unexpected upload response from backend.")

    return result


def list_investigations() -> list:
    """Retrieve the investigation history."""

    result = _request(
        "GET",
        "/investigations"
    )

    # Support either a direct list or a wrapped response.
    if isinstance(result, list):
        return result

    if isinstance(result, dict):
        for key in ("investigations", "items", "data"):
            if isinstance(result.get(key), list):
                return result[key]

    raise APIError("Unexpected investigation-list response.")


def get_investigation(inv_id: int) -> dict:
    """Retrieve one investigation and its stored flow records."""

    try:
        inv_id = int(inv_id)
    except (TypeError, ValueError) as exc:
        raise APIError("Investigation ID must be an integer.") from exc

    if inv_id <= 0:
        raise APIError("Investigation ID must be positive.")

    result = _request(
        "GET",
        f"/investigations/{inv_id}"
    )

    if not isinstance(result, dict):
        raise APIError("Unexpected investigation-detail response.")

    return result
