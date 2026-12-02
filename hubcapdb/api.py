"""Client for HubcapDB's documented REST API."""

from __future__ import annotations

from typing import Any

import httpx

API_BASE_URL = "https://hubcapmanifest.com"
DEFAULT_PAGE_SIZE = 30


class HubcapApiError(RuntimeError):
    """Raised when HubcapDB returns an error or invalid response."""


class HubcapApiClient:
    """Small synchronous client for HubcapDB's documented API."""

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = API_BASE_URL,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not api_key.strip():
            raise ValueError("An API key is required.")
        self._api_key = api_key.strip()
        self._base_url = base_url.rstrip("/")
        self._transport = transport

    def list_games(
        self,
        *,
        search: str = "",
        app_types: str = "",
        include_adult: bool = False,
        sort_by: str = "updated",
        limit: int = DEFAULT_PAGE_SIZE,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Return one page of library results."""
        params: dict[str, str | int | bool] = {
            "limit": limit,
            "offset": offset,
            "sort_by": sort_by,
            "include_adult": str(include_adult).lower(),
        }
        if search.strip():
            params["search"] = search.strip()
        if app_types:
            params["app_types"] = app_types
        return self._get_json("/api/v1/library", params=params)

    def get_status(self, app_id: str) -> dict[str, Any]:
        """Return manifest availability and file metadata for an app."""
        return self._get_json(f"/api/v1/status/{self._validate_app_id(app_id)}")

    def get_user_stats(self) -> dict[str, Any]:
        """Return API usage and account information for the configured key."""
        return self._get_json("/api/v1/user/stats")

    def get_manifest_contents(self, app_id: str) -> dict[str, Any]:
        """Return the manifest files listed for an app."""
        valid_app_id = self._validate_app_id(app_id)
        return self._get_json(f"/api/v1/manifest/{valid_app_id}/contents")

    def download_manifest(self, app_id: str) -> bytes:
        """Download a ZIP manifest for an app."""
        return self._get_bytes(f"/api/v1/manifest/{self._validate_app_id(app_id)}")

    def download_lua(self, app_id: str) -> bytes:
        """Download the full Lua manifest for an app."""
        return self._get_bytes(f"/api/v1/lua/{self._validate_app_id(app_id)}")

    def _get_json(
        self, path: str, *, params: dict[str, str | int | bool] | None = None
    ) -> dict[str, Any]:
        response = self._request(path, params=params)
        try:
            payload = response.json()
        except ValueError as exc:
            raise HubcapApiError("The API returned invalid JSON.") from exc
        if not isinstance(payload, dict):
            raise HubcapApiError("The API returned an unexpected response.")
        return payload

    def _get_bytes(self, path: str) -> bytes:
        return self._request(path).content

    def _request(
        self, path: str, *, params: dict[str, str | int | bool] | None = None
    ) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self._api_key}"}
        try:
            with httpx.Client(
                base_url=self._base_url,
                timeout=30.0,
                transport=self._transport,
                follow_redirects=False,
            ) as client:
                response = client.get(path, params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise HubcapApiError(f"Could not reach HubcapDB: {exc}") from exc
        if not response.is_success:
            detail = self._error_detail(response)
            raise HubcapApiError(f"API error {response.status_code}: {detail}")
        return response

    @staticmethod
    def _error_detail(response: httpx.Response) -> str:
        try:
            payload = response.json()
        except ValueError:
            payload = None
        if isinstance(payload, dict):
            detail = payload.get("error") or payload.get("message")
            if isinstance(detail, str) and detail:
                return detail[:300]
        return "Request failed. Check your API key and try again."

    @staticmethod
    def _validate_app_id(app_id: str) -> str:
        if not app_id.isdecimal():
            raise ValueError("App ID must contain digits only.")
        return app_id
