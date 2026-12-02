"""Safely fetch Steam game header images for library cards."""

from __future__ import annotations

import warnings
from io import BytesIO
from urllib.parse import urljoin, urlparse

import httpx
from PIL import Image, UnidentifiedImageError

MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_IMAGE_PIXELS = 16_000_000
MAX_THUMBNAIL_SIZE = (640, 320)
MAX_REDIRECTS = 3


class ThumbnailError(RuntimeError):
    """Raised when a game thumbnail cannot be fetched or decoded."""


def fit_thumbnail(image: Image.Image, background: str) -> Image.Image:
    """Letterbox an image into the standard card-thumbnail area."""
    contained = image.convert("RGB")
    contained.thumbnail(MAX_THUMBNAIL_SIZE, Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", MAX_THUMBNAIL_SIZE, background)
    left = (MAX_THUMBNAIL_SIZE[0] - contained.width) // 2
    top = (MAX_THUMBNAIL_SIZE[1] - contained.height) // 2
    canvas.paste(contained, (left, top))
    return canvas


def fetch_thumbnail(
    url: str, *, transport: httpx.BaseTransport | None = None
) -> Image.Image:
    """Fetch and downsize a Steam-hosted thumbnail without sending API credentials."""
    if not _is_supported_url(url):
        raise ThumbnailError("Thumbnail URL is not on a trusted Steam image host.")

    content = bytearray()
    current_url = url
    try:
        with httpx.Client(
            timeout=10.0,
            transport=transport,
            follow_redirects=False,
        ) as client:
            for redirect_count in range(MAX_REDIRECTS + 1):
                with client.stream(
                    "GET", current_url, headers={"Accept": "image/*"}
                ) as response:
                    if response.is_redirect:
                        location = response.headers.get("location")
                        if not location or redirect_count == MAX_REDIRECTS:
                            raise ThumbnailError("Thumbnail redirect limit exceeded.")
                        current_url = urljoin(current_url, location)
                        if not _is_supported_url(current_url):
                            raise ThumbnailError(
                                "Thumbnail redirected outside trusted Steam hosts."
                            )
                        continue
                    if response.status_code != 200:
                        raise ThumbnailError(
                            "Thumbnail request failed with HTTP "
                            f"{response.status_code}."
                        )
                    content_type = response.headers.get("content-type", "")
                    if not content_type.lower().startswith("image/"):
                        raise ThumbnailError("Thumbnail response was not an image.")
                    for chunk in response.iter_bytes():
                        content.extend(chunk)
                        if len(content) > MAX_IMAGE_BYTES:
                            raise ThumbnailError(
                                "Thumbnail exceeds the 8 MiB size limit."
                            )
                    break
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
        and "/steam/apps/" in parsed.path
    )
