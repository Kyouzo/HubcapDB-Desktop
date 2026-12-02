from __future__ import annotations

from io import BytesIO

import httpx
import pytest
from PIL import Image

from hubcapdb.api import HubcapApiClient, HubcapApiError
from hubcapdb.thumbnails import (
    ThumbnailError,
    fetch_thumbnail,
    fit_thumbnail,
)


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


def test_fetch_thumbnail_decodes_steam_image_without_auth_header() -> None:
    buffer = BytesIO()
    Image.new("RGB", (800, 400), color="blue").save(buffer, format="PNG")

    def handler(request: httpx.Request) -> httpx.Response:
        assert "Authorization" not in request.headers
        return httpx.Response(
            200,
            content=buffer.getvalue(),
            headers={"content-type": "image/png"},
        )

    image = fetch_thumbnail(
        "https://cdn.cloudflare.steamstatic.com/steam/apps/440/header.jpg",
        transport=httpx.MockTransport(handler),
    )

    assert image.size == (640, 320)


def test_fit_thumbnail_preserves_artwork_and_letterboxes() -> None:
    artwork = Image.new("RGB", (400, 300), color="purple")

    fitted = fit_thumbnail(artwork, "#282f34")

    assert fitted.size == (640, 320)
    assert fitted.getpixel((0, 0)) == (40, 47, 52)
    assert fitted.getpixel((320, 160)) == (128, 0, 128)


def test_fetch_thumbnail_rejects_untrusted_hosts() -> None:
    with pytest.raises(ThumbnailError, match="trusted Steam image host"):
        fetch_thumbnail("https://example.com/steam/apps/440/header.jpg")


def test_fetch_thumbnail_rejects_redirects_to_untrusted_hosts() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            302,
            headers={"location": "https://example.com/steal"},
        )

    with pytest.raises(ThumbnailError, match="redirected outside"):
        fetch_thumbnail(
            "https://cdn.cloudflare.steamstatic.com/steam/apps/440/header.jpg",
            transport=httpx.MockTransport(handler),
        )
