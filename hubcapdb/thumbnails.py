"""Safely fetch Steam game header images for library cards."""

from __future__ import annotations

import warnings
from io import BytesIO
from urllib.parse import urlparse

import httpx
from PIL import Image, UnidentifiedImageError

MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_IMAGE_PIXELS = 16_000_000
MAX_THUMBNAIL_SIZE = (640, 320)


class ThumbnailError(RuntimeError):
    """Raised when a game thumbnail cannot be fetched or decoded."""


def fetch_thumbnail(
    url: str, *, transport: httpx.BaseTransport | None = None
) -> Image.Image:
    """Fetch and downsize a Steam-hosted thumbnail without sending API credentials."""
    if not _is_supported_url(url):
        raise ThumbnailError("Thumbnail URL is not on a trusted Steam image host.")

    content = bytearray()
    try:
        with httpx.Client(
            timeout=10.0,
            transport=transport,
            follow_redirects=False,
        ) as client:
            with client.stream("GET", url, headers={"Accept": "image/*"}) as response:
                if response.status_code != 200:
                    raise ThumbnailError(
                        f"Thumbnail request failed with HTTP {response.status_code}."
                    )
                if not response.headers.get("content-type", "").startswith("image/"):
                    raise ThumbnailError("Thumbnail response was not an image.")
                for chunk in response.iter_bytes():
                    content.extend(chunk)
                    if len(content) > MAX_IMAGE_BYTES:
                        raise ThumbnailError("Thumbnail exceeds the 8 MiB size limit.")
    except httpx.HTTPError as exc:
        raise ThumbnailError("Could not reach the Steam image host.") from exc

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(content)) as image:
                if image.width * image.height > MAX_IMAGE_PIXELS:
                    raise ThumbnailError("Thumbnail dimensions exceed the safe limit.")
                image.thumbnail(MAX_THUMBNAIL_SIZE)
                return image.convert("RGB")
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        OSError,
        UnidentifiedImageError,
    ) as exc:
        raise ThumbnailError("Thumbnail image is invalid or too large.") from exc


def _is_supported_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
        hostname = parsed.hostname or ""
        port = parsed.port
    except ValueError:
        return False
    return (
        parsed.scheme == "https"
        and not parsed.username
        and not parsed.password
        and port in (None, 443)
        and (hostname == "steamstatic.com" or hostname.endswith(".steamstatic.com"))
        and parsed.path.startswith("/steam/apps/")
    )
