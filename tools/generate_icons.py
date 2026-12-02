"""Generate CustomTkinter-compatible PNG icons from QtAwesome glyphs."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import qtawesome as qta
from PIL import Image
from PySide6.QtCore import QSize
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]
ICON_DIR = ROOT / "assets" / "icons"
ICON_COLOR = "#bac3ca"
ICON_GLYPHS = {
    "library": "fa5s.gamepad",
    "key": "fa5s.key",
    "search": "fa5s.search",
    "reset": "fa5s.sync-alt",
    "details": "fa5s.info-circle",
    "download": "fa5s.download",
    "lua": "fa5s.file-code",
    "show": "fa5s.eye",
    "hide": "fa5s.eye-slash",
}


def save_icon(name: str, glyph: str, size: int) -> Path:
    """Render one QtAwesome glyph as a transparent PNG."""
    path = ICON_DIR / f"{name}.png"
    pixmap = qta.icon(glyph, color=ICON_COLOR).pixmap(QSize(size, size))
    if pixmap.isNull() or not pixmap.save(str(path), "PNG"):
        raise RuntimeError(f"Could not render QtAwesome icon: {glyph}")
    return path


def main() -> None:
    """Generate UI PNGs and a multi-resolution Windows icon."""
    ICON_DIR.mkdir(parents=True, exist_ok=True)
    application = QApplication.instance() or QApplication([])
    for name, glyph in ICON_GLYPHS.items():
        save_icon(name, glyph, 64)
    app_icon = save_icon("app_icon", ICON_GLYPHS["library"], 256)
    with Image.open(app_icon) as image:
        image.save(ROOT / "assets" / "app_icon.png", format="PNG")
        image.save(
            ROOT / "assets" / "app_icon.ico",
            sizes=[
                (16, 16),
                (24, 24),
                (32, 32),
                (48, 48),
                (64, 64),
                (128, 128),
                (256, 256),
            ],
        )
    application.quit()


if __name__ == "__main__":
    main()
