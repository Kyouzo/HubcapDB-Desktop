from __future__ import annotations

import httpx
import pytest

from hubcapdb.api import HubcapApiClient, HubcapApiError


def test_list_games_sends_auth_and_library_filters() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"games": [], "total_count": 0})

    client = HubcapApiClient(
        "test-secret",
        base_url="https://example.test",
        transport=httpx.MockTransport(handler),
    )
    result = client.list_games(
        search="Portal",
        app_types="game",
        include_adult=True,
        sort_by="name",
        limit=30,
        offset=60,
    )

    assert result == {"games": [], "total_count": 0}
    request = requests[0]
    assert request.headers["Authorization"] == "Bearer test-secret"
    assert request.url.path == "/api/v1/library"
    assert request.url.params["search"] == "Portal"
    assert request.url.params["app_types"] == "game"
    assert request.url.params["include_adult"] == "true"
    assert request.url.params["offset"] == "60"


def test_status_endpoint_rejects_non_numeric_app_id() -> None:
    client = HubcapApiClient("test-secret")

    with pytest.raises(ValueError, match="digits only"):
        client.get_status("not-an-app-id")


def test_download_returns_binary_response() -> None:
    content = b"manifest archive"

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=content)

    client = HubcapApiClient(
        "test-secret",
        base_url="https://example.test",
        transport=httpx.MockTransport(handler),
    )

    assert client.download_manifest("440") == content


def test_api_error_does_not_include_api_key() -> None:
    secret = "private-test-key"

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "Invalid API key"})

    client = HubcapApiClient(
        secret,
        base_url="https://example.test",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(HubcapApiError) as error:
        client.list_games()

    assert "Invalid API key" in str(error.value)
    assert secret not in str(error.value)


def test_invalid_json_response_is_reported() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"not json")

    client = HubcapApiClient(
        "test-secret",
        base_url="https://example.test",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(HubcapApiError, match="invalid JSON"):
        client.list_games()
