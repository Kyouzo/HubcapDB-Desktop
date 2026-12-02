"""CustomTkinter interface for browsing HubcapDB."""

from __future__ import annotations

import logging
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from enum import Enum
from functools import lru_cache
from pathlib import Path
from queue import Empty, Queue
from tkinter import filedialog
from typing import Any, TypeVar

import customtkinter as ctk  # type: ignore[import-untyped]
import keyring
from PIL import Image

from hubcapdb.api import DEFAULT_PAGE_SIZE, HubcapApiClient, HubcapApiError
from hubcapdb.thumbnails import (
    MAX_THUMBNAIL_SIZE,
    fetch_thumbnail,
    fit_thumbnail,
)

SERVICE_NAME = "HubcapDB-Desktop"
KEY_NAME = "api_key"
PAD_X: int = 18
PAD_Y: int = 14
SECTION_GAP: int = 14
PAGINATION_BUTTON_WIDTH: int = 100
PAGINATION_BUTTON_HEIGHT: int = 36
PAGINATION_BUTTON_GAP: int = 8
PAGINATION_BOTTOM_INSET: int = 8
PAGINATION_RIGHT_INSET: int = 20
PAGINATION_CLEARANCE: int = 12
PAGINATION_SPACER_HEIGHT: int = (
    PAGINATION_BUTTON_HEIGHT + PAGINATION_BOTTOM_INSET + PAGINATION_CLEARANCE
)
THUMBNAIL_CACHE_LIMIT = 48
THUMBNAIL_ASPECT_WIDTH = MAX_THUMBNAIL_SIZE[0]
THUMBNAIL_ASPECT_HEIGHT = MAX_THUMBNAIL_SIZE[1]
THUMBNAIL_INITIAL_SIZE = (320, 160)
SKELETON_CARD_COUNT = 6
SKELETON_IMAGE_HEIGHT = THUMBNAIL_INITIAL_SIZE[1]
COLORS = {
    "bg_base": "#171b1f",
    "bg_sidebar": "#1b2024",
    "bg_surface": "#20262b",
    "bg_elevated": "#282f34",
    "bg_hover": "#333c42",
    "border": "#323a40",
    "text_primary": "#e8ecef",
    "text_secondary": "#bac3ca",
    "text_muted": "#96a1a8",
    "accent": "#82998b",
    "accent_hover": "#94aa9c",
    "accent_text": "#151a17",
    "success": "#83a98e",
    "warning": "#c5a16b",
    "error": "#c98282",
}
STYLES = {
    "border_width": 1,
    "control_radius": 9,
    "card_radius": 12,
    "panel_radius": 14,
    "pill_radius": PAGINATION_BUTTON_HEIGHT // 2,
    "pad_x": PAD_X,
    "pad_y": PAD_Y,
    "section_gap": SECTION_GAP,
    "font_family": "Segoe UI",
}
FONT_STYLES = {
    "tiny": (9, "normal"),
    "caption": (10, "bold"),
    "small": (11, "normal"),
    "body": (12, "normal"),
    "subtitle": (13, "normal"),
    "section": (17, "bold"),
    "large": (19, "bold"),
    "title": (30, "bold"),
    "brand": (18, "bold"),
}
APP_TYPE_FILTERS = {
    "All app types": "",
    "Games": "game",
    "Applications": "application",
    "Music": "music",
}
SORT_OPTIONS = {
    "Recently updated": "updated",
    "Newest added": "date_newest",
    "Oldest added": "date_oldest",
    "Name A–Z": "name",
    "Name Z–A": "name_desc",
    "Most popular": "popular",
    "Trending": "trending",
}
T = TypeVar("T")
logger = logging.getLogger(__name__)


class ThumbnailState(Enum):
    PENDING = "pending"
    LOADING = "loading"
    LOADED = "loaded"
    FAILED = "failed"


@dataclass(slots=True)
class GameCard:
    """Own a card's widgets and its retained thumbnail image."""

    frame: ctk.CTkFrame
    thumbnail_label: ctk.CTkLabel
    title_label: ctk.CTkLabel
    metadata_labels: tuple[ctk.CTkLabel, ...]
    game_id: str
    thumbnail_url: str | None
    generation: int
    image_size: tuple[int, int] = THUMBNAIL_INITIAL_SIZE
    image: ctk.CTkImage | None = None
    layout_width: int = 0
    thumbnail_state: ThumbnailState = ThumbnailState.PENDING


@dataclass(slots=True)
class SkeletonCard:
    """Own loading placeholders for one game-card slot."""

    frame: ctk.CTkFrame
    thumbnail_area: ctk.CTkFrame
    layout_width: int = 0


@lru_cache(maxsize=16)
def font_for(style: str) -> ctk.CTkFont:
    """Return a cached CustomTkinter font from the shared font scale."""
    size, weight = FONT_STYLES[style]
    return ctk.CTkFont(family=STYLES["font_family"], size=size, weight=weight)


class ApiKeyPage(ctk.CTkFrame):  # type: ignore[misc]
    """Own API key entry, visibility, actions, and status presentation."""

    def __init__(
        self,
        master: ctk.CTkFrame,
        api_key: str,
        on_save: Callable[[str], None],
        on_remove: Callable[[], None],
        icon_loader: Callable[[str, int], ctk.CTkImage | None],
    ) -> None:
        super().__init__(master, fg_color="transparent")
        self._on_save = on_save
        self._on_remove = on_remove
        self._icon_loader = icon_loader
        self._visible = False
        self.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            self,
            text="SETTINGS  /  ACCOUNT",
            text_color=COLORS["text_muted"],
            font=font_for("caption"),
        ).grid(row=0, column=0, sticky="w", pady=(0, 5))
        ctk.CTkLabel(
            self,
            text="Connection settings",
            font=font_for("title"),
            text_color=COLORS["text_primary"],
        ).grid(row=1, column=0, sticky="w")
        ctk.CTkLabel(
            self,
            text="Manage the API key used to access your library.",
            text_color=COLORS["text_muted"],
            font=font_for("body"),
        ).grid(row=2, column=0, sticky="w", pady=(4, 18))

        panel = ctk.CTkFrame(
            self,
            fg_color=COLORS["bg_surface"],
            corner_radius=STYLES["panel_radius"],
            border_width=STYLES["border_width"],
            border_color=COLORS["border"],
        )
        panel.grid(row=3, column=0, sticky="new")
        panel.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            panel,
            text="HubcapDB API key",
            font=font_for("large"),
            text_color=COLORS["text_primary"],
        ).grid(row=0, column=0, columnspan=2, padx=PAD_X, pady=(22, 4), sticky="w")
        ctk.CTkLabel(
            panel,
            text=(
                "The key stays in Windows Credential Manager and is sent only "
                "to HubcapDB."
            ),
            text_color=COLORS["text_muted"],
            wraplength=680,
            justify="left",
        ).grid(row=1, column=0, columnspan=2, padx=PAD_X, pady=(0, 18), sticky="w")
        self.key_entry = ctk.CTkEntry(
            panel,
            placeholder_text="Paste API key…",
            show="•",
            height=44,
            corner_radius=STYLES["control_radius"],
            fg_color=COLORS["bg_elevated"],
            border_color=COLORS["border"],
            text_color=COLORS["text_primary"],
            placeholder_text_color=COLORS["text_muted"],
        )
        self.key_entry.grid(
            row=2, column=0, padx=(PAD_X, 8), pady=(0, 12), sticky="ew"
        )
        if api_key:
            self.key_entry.insert(0, api_key)
        self.visibility_button = ctk.CTkButton(
            panel,
            text="Show",
            image=self._icon_loader("show", 16),
            compound="left",
            width=86,
            height=44,
            corner_radius=STYLES["control_radius"],
            fg_color="transparent",
            border_width=STYLES["border_width"],
            border_color=COLORS["border"],
            hover_color=COLORS["bg_hover"],
            command=self._toggle_visibility,
        )
        self.visibility_button.grid(
            row=2, column=1, padx=(0, PAD_X), pady=(0, 12)
        )
        self.save_button = ctk.CTkButton(
            panel,
            text="Verify and save",
            image=self._icon_loader("key", 16),
            compound="left",
            height=38,
            corner_radius=STYLES["control_radius"],
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            text_color=COLORS["accent_text"],
            command=self._save,
        )
        self.save_button.grid(row=3, column=0, padx=PAD_X, pady=(0, 12), sticky="w")
        self.remove_button = ctk.CTkButton(
            panel,
            text="Remove saved key",
            height=38,
            corner_radius=STYLES["control_radius"],
            fg_color="transparent",
            border_width=STYLES["border_width"],
            border_color=COLORS["border"],
            hover_color=COLORS["bg_hover"],
            command=self._on_remove,
        )
        self.remove_button.grid(row=3, column=1, padx=(0, PAD_X), pady=(0, 12))
        ctk.CTkLabel(
            panel,
            text="Key is stored locally. Keep it out of screenshots and commits.",
            text_color=COLORS["text_muted"],
            font=font_for("small"),
        ).grid(row=4, column=0, columnspan=2, padx=PAD_X, pady=(0, 18), sticky="w")
        self.status_label = ctk.CTkLabel(
            self,
            text="",
            anchor="w",
            text_color=COLORS["error"],
            font=font_for("body"),
        )
        self.status_label.grid(row=4, column=0, sticky="ew", pady=(10, 0))

    def _save(self) -> None:
        self._on_save(self.key_entry.get())

    def _toggle_visibility(self) -> None:
        self._visible = not self._visible
        self.key_entry.configure(show="" if self._visible else "•")
        self.visibility_button.configure(
            text="Hide" if self._visible else "Show",
            image=self._icon_loader("hide" if self._visible else "show", 16),
        )

    def set_busy(self, busy: bool) -> None:
        state = "disabled" if busy else "normal"
        self.save_button.configure(state=state)
        self.remove_button.configure(state=state)

    def set_status(self, message: str, kind: str = "warning") -> None:
        self.status_label.configure(
            text=message,
            text_color=COLORS.get(kind, COLORS["warning"]),
        )

    def clear_key(self) -> None:
        self.key_entry.delete(0, "end")


class HubcapDesktopApp(ctk.CTk):  # type: ignore[misc]
    """Desktop library browser using HubcapDB's official API."""

    def __init__(self) -> None:
        super().__init__()
        self.title("HubcapDB Desktop")
        self.geometry("1280x820")
        self.minsize(1024, 680)
        self.configure(fg_color=COLORS["bg_base"])
        self.icon_path = Path(__file__).resolve().parents[1] / "assets" / "app_icon.ico"
        if self.icon_path.is_file():
            self.iconbitmap(default=str(self.icon_path))
        ctk.set_appearance_mode("dark")

        self.executor = ThreadPoolExecutor(max_workers=4)
        self._ui_callbacks: Queue[Callable[[], None]] = Queue()
        self._closing = False
        self.api_key = keyring.get_password(SERVICE_NAME, KEY_NAME) or ""
        self.client: HubcapApiClient | None = None
        self.api_key_page: ApiKeyPage | None = None
        self._key_verification_running = False
        self.games: list[dict[str, Any]] = []
        self.game_cards: list[GameCard] = []
        self.skeleton_cards: list[SkeletonCard] = []
        self._thumbnail_cache: OrderedDict[str, Image.Image] = OrderedDict()
        self._thumbnail_waiters: dict[str, list[GameCard]] = {}
        self._card_generation = 0
        self._last_card_layout: tuple[int, int] | None = None
        self._layout_callback_id: str | None = None
        self._visible_thumbnail_callback_id: str | None = None
        self._browse_built = False
        self._browse_grid_widgets: list[Any] = []
        self._browse_place_widgets: list[tuple[Any, dict[str, Any]]] = []
        self.results: ctk.CTkScrollableFrame
        self.pagination_spacer: ctk.CTkFrame
        self.icon_images: dict[tuple[str, int], ctk.CTkImage] = {}
        self.detail_windows: dict[str, ctk.CTkToplevel] = {}
        self.page = 0
        self.total_games = 0
        self._games_request_in_flight = False
        self._build_shell()
        self.show_browse()
        if self.api_key:
            self._make_client()
            self._load_games()
        else:
            self.show_settings()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.after(40, self._drain_ui_callbacks)

    def _build_shell(self) -> None:
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        sidebar = ctk.CTkFrame(
            self,
            width=220,
            corner_radius=0,
            fg_color=COLORS["bg_sidebar"],
            border_width=0,
        )
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_columnconfigure(0, weight=1)
        sidebar.grid_rowconfigure(5, weight=1)
        brand = ctk.CTkFrame(sidebar, fg_color="transparent")
        brand.grid(row=0, column=0, padx=20, pady=(26, 4), sticky="ew")
        brand.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(
            brand,
            text="H",
            width=38,
            height=38,
            corner_radius=STYLES["control_radius"],
            fg_color=COLORS["bg_elevated"],
            text_color=COLORS["text_primary"],
            font=font_for("large"),
        ).grid(row=0, column=0, padx=(0, 10))
        ctk.CTkLabel(
            brand,
            text="HUBCAPDB",
            font=font_for("brand"),
            text_color=COLORS["text_primary"],
        ).grid(row=0, column=1, sticky="w")
        ctk.CTkLabel(
            sidebar,
            text="STEAM LIBRARY EXPLORER",
            text_color=COLORS["text_muted"],
            font=font_for("caption"),
        ).grid(row=1, column=0, padx=22, pady=(0, 26), sticky="w")
        ctk.CTkLabel(
            sidebar,
            text="WORKSPACE",
            text_color=COLORS["text_muted"],
            font=font_for("caption"),
        ).grid(row=2, column=0, padx=18, pady=(0, 8), sticky="w")
        self.nav_library = ctk.CTkButton(
            sidebar,
            text="Game library",
            image=self._icon("library", 17),
            compound="left",
            anchor="w",
            height=42,
            corner_radius=STYLES["control_radius"],
            fg_color="transparent",
            hover_color=COLORS["bg_hover"],
            text_color=COLORS["text_secondary"],
            command=self.show_browse,
        )
        self.nav_library.grid(row=3, column=0, padx=10, pady=3, sticky="ew")
        self.nav_settings = ctk.CTkButton(
            sidebar,
            text="API key",
            image=self._icon("key", 17),
            compound="left",
            anchor="w",
            height=42,
            corner_radius=STYLES["control_radius"],
            fg_color="transparent",
            hover_color=COLORS["bg_hover"],
            text_color=COLORS["text_secondary"],
            command=self.show_settings,
        )
        self.nav_settings.grid(row=4, column=0, padx=10, pady=3, sticky="ew")
        connection = ctk.CTkFrame(
            sidebar,
            fg_color=COLORS["bg_surface"],
            corner_radius=STYLES["control_radius"],
            border_width=STYLES["border_width"],
            border_color=COLORS["border"],
        )
        connection.grid(row=5, column=0, padx=14, pady=16, sticky="sew")
        connection.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            connection,
            text="API CONNECTION",
            text_color=COLORS["text_muted"],
            font=font_for("caption"),
        ).grid(row=0, column=0, padx=12, pady=(12, 4), sticky="w")
        connected = bool(self.api_key)
        self.connection_status = ctk.CTkLabel(
            connection,
            text="●  Key saved" if connected else "●  Setup required",
            text_color=COLORS["success"] if connected else COLORS["warning"],
            font=font_for("body"),
        )
        self.connection_status.grid(row=1, column=0, padx=12, sticky="w")
        ctk.CTkLabel(
            connection,
            text="Stored in Windows Credential Manager",
            text_color=COLORS["text_muted"],
            font=font_for("small"),
            wraplength=170,
            justify="left",
        ).grid(row=2, column=0, padx=12, pady=(4, 12), sticky="w")

        self.page_frame = ctk.CTkFrame(
            self,
            fg_color=COLORS["bg_base"],
            corner_radius=0,
            border_width=0,
        )
        self.page_frame.grid(
            row=0,
            column=1,
            padx=PAD_X + 12,
            pady=(PAD_Y + 12, PAD_Y),
            sticky="nsew",
        )
        self.page_frame.grid_columnconfigure(0, weight=1)
        self.page_frame.grid_rowconfigure(2, weight=1)

    def _set_active_nav(self, page: str) -> None:
        for button, selected in (
            (self.nav_library, page == "library"),
            (self.nav_settings, page == "settings"),
        ):
            button.configure(
                fg_color=COLORS["bg_hover"] if selected else "transparent",
                text_color=(
                    COLORS["text_primary"] if selected else COLORS["text_secondary"]
                ),
            )

    def _icon(self, name: str, size: int) -> ctk.CTkImage | None:
        cache_key = (name, size)
        if cache_key in self.icon_images:
            return self.icon_images[cache_key]
        icon_path = (
            Path(__file__).resolve().parents[1] / "assets" / "icons" / f"{name}.png"
        )
        if not icon_path.is_file():
            return None
        with Image.open(icon_path) as source:
            image = source.convert("RGBA")
        icon = ctk.CTkImage(light_image=image, dark_image=image, size=(size, size))
        self.icon_images[cache_key] = icon
        return icon

    def show_browse(self) -> None:
        if self._browse_built:
            self.page_frame.grid_rowconfigure(2, weight=1)
            if self.api_key_page is not None and self.api_key_page.winfo_exists():
                self.api_key_page.grid_remove()
            self._set_active_nav("library")
            for widget in self._browse_grid_widgets:
                widget.grid()
            for widget, placement in self._browse_place_widgets:
                widget.place(**placement)
            self._set_browse_controls_enabled(not self._games_request_in_flight)
            self._update_pagination_controls()
            return
        self.page_frame.grid_rowconfigure(2, weight=1)
        self._set_active_nav("library")
        controls = ctk.CTkFrame(
            self.page_frame,
            fg_color=COLORS["bg_surface"],
            corner_radius=STYLES["card_radius"],
            border_width=0,
        )
        controls.grid(row=0, column=0, sticky="ew", pady=(0, SECTION_GAP))
        controls.grid_columnconfigure(0, weight=1)
        self.search_entry = ctk.CTkEntry(
            controls,
            placeholder_text="Search by game name or App ID",
            height=40,
            corner_radius=STYLES["control_radius"],
            fg_color=COLORS["bg_elevated"],
            border_color=COLORS["border"],
            text_color=COLORS["text_primary"],
            placeholder_text_color=COLORS["text_muted"],
        )
        self.search_entry.grid(row=0, column=0, padx=(12, 8), pady=(12, 8), sticky="ew")
        self.search_entry.bind("<Return>", lambda _event: self._search())
        self.search_button = ctk.CTkButton(
            controls,
            text="Search",
            image=self._icon("search", 15),
            compound="left",
            width=92,
            height=40,
            corner_radius=STYLES["control_radius"],
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            text_color=COLORS["accent_text"],
            command=self._search,
        )
        self.search_button.grid(row=0, column=1, padx=(0, 8), pady=(12, 8))
        self.sort_menu = ctk.CTkOptionMenu(
            controls,
            values=[
                "Recently updated",
                "Newest added",
                "Oldest added",
                "Name A–Z",
                "Name Z–A",
                "Most popular",
                "Trending",
            ],
            command=lambda _value: self._search(),
            width=175,
            height=40,
            corner_radius=STYLES["control_radius"],
            fg_color=COLORS["bg_elevated"],
            button_color=COLORS["bg_elevated"],
            button_hover_color=COLORS["bg_hover"],
            dropdown_fg_color=COLORS["bg_elevated"],
            dropdown_hover_color=COLORS["bg_hover"],
            dropdown_text_color=COLORS["text_primary"],
            text_color=COLORS["text_primary"],
        )
        self.sort_menu.grid(row=0, column=2, padx=(0, 12), pady=(12, 8))
        self.type_menu = ctk.CTkOptionMenu(
            controls,
            values=["All app types", "Games", "Applications", "Music"],
            command=lambda _value: self._search(),
            width=165,
            height=36,
            corner_radius=STYLES["control_radius"],
            fg_color=COLORS["bg_elevated"],
            button_color=COLORS["bg_elevated"],
            button_hover_color=COLORS["bg_hover"],
            dropdown_fg_color=COLORS["bg_elevated"],
            dropdown_hover_color=COLORS["bg_hover"],
            dropdown_text_color=COLORS["text_primary"],
            text_color=COLORS["text_primary"],
        )
        self.type_menu.grid(row=1, column=0, padx=12, pady=(0, 12), sticky="w")
        self.adult_switch = ctk.CTkSwitch(
            controls,
            text="Include adult",
            command=self._search,
            progress_color=COLORS["accent"],
            button_color=COLORS["bg_surface"],
            button_hover_color=COLORS["bg_hover"],
            text_color=COLORS["text_primary"],
        )
        self.adult_switch.grid(row=1, column=1, padx=8, pady=(0, 12))
        self.reset_button = ctk.CTkButton(
            controls,
            text="Reset filters",
            image=self._icon("reset", 15),
            compound="left",
            width=110,
            height=36,
            corner_radius=STYLES["control_radius"],
            fg_color="transparent",
            border_width=STYLES["border_width"],
            border_color=COLORS["border"],
            hover_color=COLORS["bg_hover"],
            command=self._reset_filters,
        )
        self.reset_button.grid(
            row=1, column=2, padx=(0, 12), pady=(0, 12), sticky="e"
        )

        result_header = ctk.CTkFrame(self.page_frame, fg_color="transparent")
        result_header.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        result_header.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            result_header,
            text="Games",
            text_color=COLORS["text_primary"],
            font=font_for("section"),
        ).grid(row=0, column=0, sticky="w")
        self.results_summary = ctk.CTkLabel(
            result_header,
            text="",
            text_color=COLORS["text_muted"],
            font=font_for("body"),
        )
        self.results_summary.grid(row=0, column=1, sticky="e")
        self.status_label = ctk.CTkLabel(
            result_header,
            text="",
            width=280,
            height=20,
            anchor="e",
            justify="right",
            wraplength=280,
            text_color=COLORS["text_secondary"],
            font=font_for("body"),
        )
        self.status_label.grid(row=0, column=2, padx=(12, 0), sticky="e")

        self.results = ctk.CTkScrollableFrame(
            self.page_frame,
            fg_color="transparent",
            corner_radius=0,
            scrollbar_button_color=COLORS["border"],
        )
        self.results.grid(row=2, column=0, sticky="nsew")
        self.pagination_spacer = ctk.CTkFrame(
            self.results,
            height=PAGINATION_SPACER_HEIGHT,
            fg_color="transparent",
        )
        self.pagination_spacer.grid_propagate(False)
        self.results.bind("<Configure>", self._schedule_card_layout, add="+")
        self.results.bind_all("<MouseWheel>", self._on_results_mousewheel, add="+")
        self.results._parent_canvas.bind(
            "<Configure>", self._schedule_visible_thumbnail_load, add="+"
        )
        self.results._scrollbar.bind(
            "<B1-Motion>", self._schedule_visible_thumbnail_load, add="+"
        )
        self.results._scrollbar.bind(
            "<ButtonRelease-1>", self._schedule_visible_thumbnail_load, add="+"
        )
        page_count = max(
            1, (self.total_games + DEFAULT_PAGE_SIZE - 1) // DEFAULT_PAGE_SIZE
        )
        self.page_label = ctk.CTkLabel(
            self.page_frame,
            text=f"Page {self.page + 1} of {page_count}",
            width=136,
            height=PAGINATION_BUTTON_HEIGHT,
            corner_radius=STYLES["pill_radius"],
            bg_color=COLORS["bg_base"],
            fg_color=COLORS["bg_elevated"],
            text_color=COLORS["text_secondary"],
            font=font_for("small"),
        )
        self.page_label.place(
            relx=0,
            rely=1,
            anchor="sw",
            y=-PAGINATION_BOTTOM_INSET,
        )
        self.previous_button = ctk.CTkButton(
            self.page_frame,
            text="←  Previous",
            width=PAGINATION_BUTTON_WIDTH,
            height=PAGINATION_BUTTON_HEIGHT,
            corner_radius=STYLES["pill_radius"],
            border_width=0,
            bg_color=COLORS["bg_base"],
            fg_color=COLORS["bg_surface"],
            hover_color=COLORS["bg_hover"],
            text_color=COLORS["text_secondary"],
            text_color_disabled=COLORS["text_muted"],
            command=self._previous_page,
        )
        self.previous_button.place(
            relx=1,
            rely=1,
            anchor="se",
            x=(
                -PAGINATION_RIGHT_INSET
                - PAGINATION_BUTTON_WIDTH
                - PAGINATION_BUTTON_GAP
            ),
            y=-PAGINATION_BOTTOM_INSET,
        )
        self.next_button = ctk.CTkButton(
            self.page_frame,
            text="Next  →",
            width=PAGINATION_BUTTON_WIDTH,
            height=PAGINATION_BUTTON_HEIGHT,
            corner_radius=STYLES["pill_radius"],
            border_width=0,
            bg_color=COLORS["bg_base"],
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            text_color=COLORS["accent_text"],
            text_color_disabled=COLORS["text_muted"],
            command=self._next_page,
        )
        self.next_button.place(
            relx=1,
            rely=1,
            anchor="se",
            x=-PAGINATION_RIGHT_INSET,
            y=-PAGINATION_BOTTOM_INSET,
        )
        self._set_browse_controls_enabled(not self._games_request_in_flight)
        self.results_summary.configure(
            text=f"{len(self.games)} shown  ·  {self.total_games:,} total"
        )
        self._update_pagination_controls()
        self._browse_grid_widgets = [
            controls,
            result_header,
            self.results._parent_frame,
        ]
        self._browse_place_widgets = [
            (
                self.page_label,
                {
                    "relx": 0,
                    "rely": 1,
                    "anchor": "sw",
                    "y": -PAGINATION_BOTTOM_INSET,
                },
            ),
            (
                self.previous_button,
                {
                    "relx": 1,
                    "rely": 1,
                    "anchor": "se",
                    "x": (
                        -PAGINATION_RIGHT_INSET
                        - PAGINATION_BUTTON_WIDTH
                        - PAGINATION_BUTTON_GAP
                    ),
                    "y": -PAGINATION_BOTTOM_INSET,
                },
            ),
            (
                self.next_button,
                {
                    "relx": 1,
                    "rely": 1,
                    "anchor": "se",
                    "x": -PAGINATION_RIGHT_INSET,
                    "y": -PAGINATION_BOTTOM_INSET,
                },
            ),
        ]
        self._browse_built = True

    def _reset_filters(self) -> None:
        self.search_entry.delete(0, "end")
        self.type_menu.set("All app types")
        self.sort_menu.set("Recently updated")
        self.adult_switch.deselect()
        self._search()

    def show_settings(self) -> None:
        self._hide_browse_widgets()
        self.page_frame.grid_rowconfigure(2, weight=0)
        self._set_active_nav("settings")
        if self.api_key_page is not None and self.api_key_page.winfo_exists():
            self.api_key_page.grid()
        else:
            self.api_key_page = ApiKeyPage(
                self.page_frame,
                api_key=self.api_key,
                on_save=self._save_key,
                on_remove=self._remove_key,
                icon_loader=self._icon,
            )
            self.api_key_page.grid(row=0, column=0, sticky="new")

    def _search(self) -> None:
        if self._games_request_in_flight:
            return
        self._load_games(requested_page=0)

    def _load_games(self, requested_page: int | None = None) -> None:
        if self._games_request_in_flight:
            return
        client = self.client
        if client is None:
            self.status_label.configure(
                text="Add your API key in API Key settings.",
                text_color=COLORS["warning"],
            )
            return
        app_types = APP_TYPE_FILTERS[self.type_menu.get()]
        search = self.search_entry.get().strip()
        sort_by = SORT_OPTIONS[self.sort_menu.get()]
        include_adult = bool(self.adult_switch.get())
        self.status_label.configure(
            text="Loading library…", text_color=COLORS["text_secondary"]
        )
        page = self.page if requested_page is None else requested_page
        self._games_request_in_flight = True
        self._set_browse_controls_enabled(False)
        self._update_pagination_controls()
        self._show_loading_skeletons()
        self._submit(
            lambda: client.list_games(
                search=search,
                app_types=app_types,
                include_adult=include_adult,
                sort_by=sort_by,
                limit=DEFAULT_PAGE_SIZE,
                offset=page * DEFAULT_PAGE_SIZE,
            ),
            lambda payload: self._show_games(payload, page),
            on_error=self._games_load_failed,
        )

    def _show_games(
        self,
        payload: dict[str, Any],
        loaded_page: int | None = None,
    ) -> None:
        games = [g for g in payload.get("games", []) if isinstance(g, dict)]
        self.total_games = int(payload.get("total_count", 0))
        if loaded_page is not None:
            self.page = loaded_page
        self._card_generation += 1
        self._clear_result_cards()
        self.games = games
        self._games_request_in_flight = False
        self._set_browse_controls_enabled(True)
        self.results_summary.configure(
            text=f"{len(self.games)} shown  ·  {self.total_games:,} total"
        )
        page_count = max(
            1, (self.total_games + DEFAULT_PAGE_SIZE - 1) // DEFAULT_PAGE_SIZE
        )
        self.page_label.configure(text=f"Page {self.page + 1} of {page_count}")
        self._update_pagination_controls()
        self.status_label.configure(text="", text_color=COLORS["text_secondary"])
        if not self.games:
            ctk.CTkLabel(
                self.results,
                text="No games found\nTry changing your search or filters.",
                text_color=COLORS["text_muted"],
                font=font_for("subtitle"),
                justify="center",
                height=180,
            ).grid(row=0, column=0, padx=16, pady=24, sticky="ew")
            self._layout_cards()
            return
        for game in self.games:
            self._add_game_card(game)
        self._layout_cards()

    def _games_load_failed(self, error: Exception) -> None:
        self._games_request_in_flight = False
        self._card_generation += 1
        self._clear_result_cards()
        self._set_browse_controls_enabled(True)
        self._update_pagination_controls()
        if self.games:
            for game in self.games:
                self._add_game_card(game)
        else:
            ctk.CTkLabel(
                self.results,
                text="Library could not be loaded.\nCheck the connection and retry.",
                text_color=COLORS["text_muted"],
                font=font_for("subtitle"),
                justify="center",
                height=180,
            ).grid(row=0, column=0, padx=16, pady=24, sticky="ew")
        self._layout_cards()
        self._show_error(error)

    def _show_loading_skeletons(self) -> None:
        self._card_generation += 1
        self._clear_result_cards()
        for _ in range(SKELETON_CARD_COUNT):
            self._add_skeleton_card()
        self._layout_cards()

    def _clear_result_cards(self) -> None:
        for child in self.results.winfo_children():
            if child is not self.pagination_spacer:
                child.destroy()
        self.game_cards.clear()
        self.skeleton_cards.clear()
        self._last_card_layout = None

    def _set_browse_controls_enabled(self, enabled: bool) -> None:
        state = "normal" if enabled else "disabled"
        self.search_entry.configure(state=state)
        self.search_button.configure(state=state)
        self.sort_menu.configure(state=state)
        self.type_menu.configure(state=state)
        self.adult_switch.configure(state=state)
        self.reset_button.configure(state=state)

    def _update_pagination_controls(self) -> None:
        loading = self._games_request_in_flight
        self.previous_button.configure(
            state="disabled" if loading or self.page <= 0 else "normal"
        )
        has_next_page = (self.page + 1) * DEFAULT_PAGE_SIZE < self.total_games
        self.next_button.configure(
            state="disabled" if loading or not has_next_page else "normal"
        )

    def _add_skeleton_card(self) -> None:
        frame = ctk.CTkFrame(
            self.results,
            fg_color=COLORS["bg_surface"],
            corner_radius=STYLES["card_radius"],
            border_width=0,
        )
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(5, weight=1)
        thumbnail_area = ctk.CTkFrame(
            frame,
            height=SKELETON_IMAGE_HEIGHT,
            fg_color=COLORS["bg_elevated"],
            corner_radius=STYLES["control_radius"],
        )
        thumbnail_area.grid(row=0, column=0, padx=8, pady=(8, 0), sticky="ew")
        thumbnail_area.grid_propagate(False)
        bars = (
            (1, 260, 14, (10, 8)),
            (2, 160, 10, (0, 8)),
            (3, 210, 10, (0, 4)),
            (4, 140, 8, (0, 10)),
        )
        for row, bar_width, bar_height, vertical_padding in bars:
            bar = ctk.CTkFrame(
                frame,
                width=bar_width,
                height=bar_height,
                fg_color=COLORS["bg_hover"],
                corner_radius=STYLES["pill_radius"],
            )
            bar.grid(
                row=row,
                column=0,
                padx=14,
                pady=vertical_padding,
                sticky="w",
            )
            bar.grid_propagate(False)
        ctk.CTkFrame(
            frame,
            height=36,
            fg_color=COLORS["bg_elevated"],
            corner_radius=STYLES["control_radius"],
        ).grid(row=6, column=0, padx=14, pady=(0, 14), sticky="ew")
        skeleton = SkeletonCard(frame=frame, thumbnail_area=thumbnail_area)
        self.skeleton_cards.append(skeleton)
        frame.bind(
            "<Configure>",
            lambda _event, selected=skeleton: self._resize_skeleton_card(selected),
            add="+",
        )

    def _resize_skeleton_card(self, card: SkeletonCard) -> None:
        width = card.frame.winfo_width()
        if width <= 1 or width == card.layout_width:
            return
        widget_scaling = ctk.ScalingTracker.get_widget_scaling(self)
        logical_width = round(width / widget_scaling)
        image_width = min(MAX_THUMBNAIL_SIZE[0], max(1, logical_width - 16))
        image_height = max(
            1,
            round(image_width * THUMBNAIL_ASPECT_HEIGHT / THUMBNAIL_ASPECT_WIDTH),
        )
        card.thumbnail_area.configure(height=image_height)
        card.layout_width = width

    def _add_game_card(self, game: dict[str, Any]) -> None:
        card_frame = ctk.CTkFrame(
            self.results,
            fg_color=COLORS["bg_surface"],
            corner_radius=STYLES["card_radius"],
            border_width=0,
        )
        card_frame.grid_columnconfigure(0, weight=1)
        card_frame.grid_rowconfigure(5, weight=1)
        name = str(game.get("game_name") or "Unknown title")
        app_id = str(game.get("game_id") or "")
        image_label = ctk.CTkLabel(
            card_frame,
            text="Thumbnail pending",
            height=THUMBNAIL_INITIAL_SIZE[1],
            corner_radius=STYLES["control_radius"],
            fg_color=COLORS["bg_elevated"],
            text_color=COLORS["text_muted"],
        )
        image_label.grid(row=0, column=0, padx=8, pady=(8, 0), sticky="ew")
        title_label = ctk.CTkLabel(
            card_frame,
            text=name,
            font=font_for("subtitle"),
            text_color=COLORS["text_primary"],
            anchor="w",
            justify="left",
        )
        title_label.grid(row=1, column=0, padx=14, pady=(10, 8), sticky="ew")
        app_details_label = ctk.CTkLabel(
            card_frame,
            text=f"APP ID  {app_id}   ·   {str(game.get('app_type', 'game')).upper()}",
            text_color=COLORS["text_muted"],
            anchor="w",
            font=font_for("caption"),
        )
        app_details_label.grid(row=2, column=0, padx=14, pady=(0, 8), sticky="ew")
        manifest_label = ctk.CTkLabel(
            card_frame,
            text=self._manifest_summary(game),
            text_color=COLORS["text_secondary"],
            anchor="w",
            font=font_for("small"),
        )
        manifest_label.grid(row=3, column=0, padx=14, pady=(0, 4), sticky="ew")
        updated = (
            game.get("manifest_updated")
            or game.get("uploaded_date")
            or "Date unavailable"
        )
        updated_label = ctk.CTkLabel(
            card_frame,
            text=f"Updated {updated}",
            text_color=COLORS["text_muted"],
            anchor="w",
            font=font_for("tiny"),
        )
        updated_label.grid(row=4, column=0, padx=14, pady=(0, 10), sticky="ew")
        ctk.CTkButton(
            card_frame,
            text="View details",
            image=self._icon("details", 15),
            compound="left",
            height=36,
            corner_radius=STYLES["control_radius"],
            fg_color=COLORS["bg_elevated"],
            hover_color=COLORS["bg_hover"],
            text_color=COLORS["text_secondary"],
            command=lambda selected=game: self._open_details(selected),
        ).grid(row=6, column=0, padx=14, pady=(0, 14), sticky="ew")
        image_url = game.get("header_image")
        card = GameCard(
            frame=card_frame,
            thumbnail_label=image_label,
            title_label=title_label,
            metadata_labels=(app_details_label, manifest_label, updated_label),
            game_id=app_id,
            thumbnail_url=(
                image_url if isinstance(image_url, str) and image_url else None
            ),
            generation=self._card_generation,
        )
        self.game_cards.append(card)
        card_frame.bind(
            "<Configure>",
            lambda _event, selected=card: self._resize_game_card(selected),
            add="+",
        )
        if card.thumbnail_url is None:
            self._show_thumbnail_fallback(card)

    def _resize_game_card(self, card: GameCard) -> None:
        width = card.frame.winfo_width()
        if width <= 1 or width == card.layout_width:
            return
        widget_scaling = ctk.ScalingTracker.get_widget_scaling(self)
        logical_width = round(width / widget_scaling)
        image_width = min(MAX_THUMBNAIL_SIZE[0], max(1, logical_width - 16))
        image_height = max(
            1,
            round(image_width * THUMBNAIL_ASPECT_HEIGHT / THUMBNAIL_ASPECT_WIDTH),
        )
        card.image_size = (image_width, image_height)
        card.thumbnail_label.configure(height=image_height)
        wraplength = max(160, logical_width - 28)
        card.title_label.configure(wraplength=wraplength)
        for label in card.metadata_labels:
            label.configure(wraplength=wraplength)
        if card.image is not None:
            card.image.configure(size=card.image_size)
        card.layout_width = width

    def _schedule_card_layout(self, _event: Any = None) -> None:
        if self._layout_callback_id is None:
            self._layout_callback_id = self.after_idle(self._layout_cards)

    def _layout_cards(self) -> None:
        self._layout_callback_id = None
        if not self._browse_built:
            return
        widget_scaling = ctk.ScalingTracker.get_widget_scaling(self)
        width = max(round(self.results.winfo_width() / widget_scaling), 320)
        columns = max(1, min(3, (width - 20) // 480))
        card_frames = [card.frame for card in self.game_cards]
        card_frames.extend(card.frame for card in self.skeleton_cards)
        layout = (columns, len(card_frames))
        if layout == self._last_card_layout:
            return
        for column in range(3):
            self.results.grid_columnconfigure(
                column, weight=1 if column < columns else 0
            )
        for index, frame in enumerate(card_frames):
            frame.grid(
                row=index // columns,
                column=index % columns,
                padx=7,
                pady=7,
                sticky="nsew",
            )
        spacer_row = max(1, (len(card_frames) + columns - 1) // columns)
        self.pagination_spacer.grid(
            row=spacer_row,
            column=0,
            columnspan=columns,
            sticky="ew",
        )
        self._last_card_layout = layout
        self._schedule_visible_thumbnail_load()

    def _on_results_mousewheel(self, event: Any) -> None:
        if self.results.check_if_master_is_canvas(event.widget):
            self._schedule_visible_thumbnail_load()

    def _schedule_visible_thumbnail_load(self, _event: Any = None) -> None:
        if self._visible_thumbnail_callback_id is None:
            self._visible_thumbnail_callback_id = self.after_idle(
                self._load_visible_thumbnails
            )

    def _load_visible_thumbnails(self) -> None:
        self._visible_thumbnail_callback_id = None
        if not self._browse_built or not self.results.winfo_ismapped():
            return
        canvas = self.results._parent_canvas
        if canvas.winfo_width() <= 1 or canvas.winfo_height() <= 1:
            return
        visible_top = canvas.canvasy(0)
        visible_bottom = visible_top + canvas.winfo_height()
        prefetch_boundary = THUMBNAIL_INITIAL_SIZE[1]
        for card in self.game_cards:
            if card.thumbnail_state is not ThumbnailState.PENDING:
                continue
            card_top = card.frame.winfo_y()
            card_bottom = card_top + card.frame.winfo_height()
            if (
                card_bottom >= visible_top - prefetch_boundary
                and card_top <= visible_bottom + prefetch_boundary
            ):
                self._load_thumbnail(card)

    def _load_thumbnail(self, card: GameCard) -> None:
        url = card.thumbnail_url
        if card.thumbnail_state is not ThumbnailState.PENDING:
            return
        if url is None:
            self._show_thumbnail_fallback(card)
            return
        cached_image = self._thumbnail_cache.get(url)
        if cached_image is not None:
            self._thumbnail_cache.move_to_end(url)
            card.thumbnail_state = ThumbnailState.LOADED
            self._display_thumbnail(card, cached_image)
            return
        card.thumbnail_state = ThumbnailState.LOADING
        card.thumbnail_label.configure(text="Loading thumbnail…")
        waiters = self._thumbnail_waiters.setdefault(url, [])
        waiters.append(card)
        if len(waiters) > 1:
            return
        self._submit(
            lambda: fit_thumbnail(
                fetch_thumbnail(url),
                COLORS["bg_elevated"],
            ),
            lambda image: self._thumbnail_loaded(url, image),
            on_error=lambda error: self._thumbnail_failed(url, error),
        )

    def _thumbnail_loaded(self, url: str, image: Image.Image) -> None:
        waiters = self._thumbnail_waiters.pop(url, [])
        self._thumbnail_cache[url] = image
        self._thumbnail_cache.move_to_end(url)
        while len(self._thumbnail_cache) > THUMBNAIL_CACHE_LIMIT:
            self._thumbnail_cache.popitem(last=False)
        for card in waiters:
            if (
                card.generation != self._card_generation
                or not card.thumbnail_label.winfo_exists()
            ):
                continue
            card.thumbnail_state = ThumbnailState.LOADED
            self._display_thumbnail(card, image)

    def _thumbnail_failed(self, url: str, error: Exception) -> None:
        waiters = self._thumbnail_waiters.pop(url, [])
        for card in waiters:
            if (
                card.generation != self._card_generation
                or not card.thumbnail_label.winfo_exists()
            ):
                continue
            logger.warning(
                "Thumbnail load failed for game %s: %s",
                card.game_id,
                error,
            )
            self._show_thumbnail_fallback(card)

    @staticmethod
    def _display_thumbnail(card: GameCard, image: Image.Image) -> None:
        if not card.thumbnail_label.winfo_exists():
            return
        thumbnail = ctk.CTkImage(
            light_image=image,
            dark_image=image,
            size=card.image_size,
        )
        card.image = thumbnail
        card.thumbnail_label.configure(image=thumbnail, text="")

    def _show_thumbnail_fallback(self, card: GameCard) -> None:
        card.thumbnail_state = ThumbnailState.FAILED
        if card.thumbnail_label.winfo_exists():
            fallback = self._icon("library", 56)
            card.image = fallback
            card.thumbnail_label.configure(
                image=fallback,
                text="" if fallback is not None else "Thumbnail unavailable",
            )

    @staticmethod
    def _manifest_summary(game: dict[str, Any]) -> str:
        available = (
            "Manifest available" if game.get("manifest_available") else "No manifest"
        )
        size = game.get("manifest_size")
        size_text = f"{size:,} bytes" if isinstance(size, int) else "Size unavailable"
        return f"{available}  ·  {size_text}"

    def _open_details(self, game: dict[str, Any]) -> None:
        client = self.client
        if client is None:
            return
        app_id = str(game.get("game_id") or "")
        if not app_id.isdecimal():
            self._set_status("Game has an invalid App ID.", "error")
            return
        existing_window = self.detail_windows.get(app_id)
        if existing_window is not None and existing_window.winfo_exists():
            existing_window.focus_force()
            return
        window = ctk.CTkToplevel(self)
        self.detail_windows[app_id] = window
        window.title(f"{game.get('game_name', 'Game')} — Details")
        if self.icon_path.is_file():
            window.iconbitmap(default=str(self.icon_path))
        window.geometry("720x560")
        window.minsize(560, 420)
        window.protocol("WM_DELETE_WINDOW", lambda: self._close_details(app_id))
        window.grid_columnconfigure(0, weight=1)
        window.grid_rowconfigure(2, weight=1)
        ctk.CTkLabel(
            window,
            text=str(game.get("game_name") or "Game details"),
            font=font_for("large"),
            anchor="w",
        ).grid(row=0, column=0, padx=20, pady=(20, 4), sticky="ew")
        ctk.CTkLabel(
            window,
            text=f"App ID {app_id}  ·  {game.get('app_type', 'game')}",
            text_color=COLORS["text_muted"],
            anchor="w",
        ).grid(row=1, column=0, padx=20, pady=(0, 12), sticky="ew")
        details = ctk.CTkScrollableFrame(
            window,
            fg_color="transparent",
            corner_radius=0,
            scrollbar_button_color=COLORS["border"],
        )
        details.grid(row=2, column=0, padx=20, pady=8, sticky="nsew")
        ctk.CTkLabel(
            details,
            text="Loading status and manifest contents…",
            text_color=COLORS["text_muted"],
        ).grid(row=0, column=0, columnspan=2, padx=8, pady=16, sticky="w")
        action_row = ctk.CTkFrame(window, fg_color="transparent")
        action_row.grid(row=3, column=0, padx=20, pady=(8, 18), sticky="ew")
        ctk.CTkButton(
            action_row,
            text="Download ZIP",
            image=self._icon("download", 15),
            compound="left",
            fg_color=COLORS["accent"],
            hover_color=COLORS["accent_hover"],
            text_color=COLORS["accent_text"],
            command=lambda: self._download(app_id, "manifest"),
        ).grid(row=0, column=0, padx=(0, 8))
        ctk.CTkButton(
            action_row,
            text="Download Lua",
            image=self._icon("lua", 15),
            compound="left",
            fg_color=COLORS["bg_elevated"],
            hover_color=COLORS["bg_hover"],
            border_width=STYLES["border_width"],
            border_color=COLORS["border"],
            command=lambda: self._download(app_id, "lua"),
        ).grid(row=0, column=1)
        self._submit(
            lambda: (
                client.get_status(app_id),
                client.get_manifest_contents(app_id),
            ),
            lambda result: self._show_details(details, result),
            on_error=lambda error: self._show_details_error(details, str(error)),
        )

    def _close_details(self, app_id: str) -> None:
        window = self.detail_windows.pop(app_id, None)
        if window is not None and window.winfo_exists():
            window.destroy()

    def _show_details(
        self,
        frame: ctk.CTkScrollableFrame,
        result: tuple[dict[str, Any], dict[str, Any]],
    ) -> None:
        status, contents = result
        manifests = contents.get("manifests", [])
        if not frame.winfo_exists():
            return
        for child in frame.winfo_children():
            child.destroy()
        frame.grid_columnconfigure((0, 1), weight=1)
        availability = (
            "Available"
            if status.get("manifest_file_exists") is True
            else "Missing"
            if status.get("manifest_file_exists") is False
            else "Unknown"
        )
        update_status = (
            "Needed"
            if status.get("needs_update") is True
            else "Current"
            if status.get("needs_update") is False
            else "Unknown"
        )
        metrics = [
            ("AVAILABILITY", availability),
            ("UPDATE STATUS", update_status),
            ("ARCHIVE SIZE", self._format_size(status.get("file_size"))),
            (
                "MANIFESTS",
                str(contents.get("manifest_count", len(manifests))),
            ),
        ]
        for index, (label, value) in enumerate(metrics):
            tile = ctk.CTkFrame(
                frame,
                fg_color=COLORS["bg_surface"],
                corner_radius=STYLES["control_radius"],
                border_width=0,
            )
            tile.grid(
                row=index // 2,
                column=index % 2,
                padx=5,
                pady=(4, 16),
                sticky="nsew",
            )
            ctk.CTkLabel(
                tile,
                text=label,
                text_color=COLORS["text_muted"],
                font=font_for("tiny"),
            ).grid(row=0, column=0, padx=11, pady=(11, 3), sticky="w")
            ctk.CTkLabel(
                tile,
                text=value,
                text_color=COLORS["text_primary"],
                font=font_for("subtitle"),
            ).grid(row=1, column=0, padx=11, pady=(0, 11), sticky="w")
        ctk.CTkLabel(
            frame,
            text="MANIFEST CONTENTS",
            text_color=COLORS["text_muted"],
            font=font_for("caption"),
        ).grid(row=2, column=0, columnspan=2, padx=8, pady=(0, 8), sticky="w")
        if isinstance(manifests, list) and manifests:
            for index, manifest in enumerate(manifests, start=3):
                if isinstance(manifest, dict):
                    row = ctk.CTkFrame(
                        frame,
                        fg_color=COLORS["bg_surface"],
                        corner_radius=STYLES["control_radius"],
                    )
                    row.grid(
                        row=index,
                        column=0,
                        columnspan=2,
                        padx=5,
                        pady=3,
                        sticky="ew",
                    )
                    row.grid_columnconfigure(1, weight=1)
                    ctk.CTkLabel(
                        row,
                        text=f"DEPOT  {manifest.get('depot_id', '?')}",
                        text_color=COLORS["text_secondary"],
                        font=font_for("small"),
                    ).grid(row=0, column=0, padx=12, pady=11, sticky="w")
                    ctk.CTkLabel(
                        row,
                        text=f"Manifest ID  {manifest.get('manifest_id', '?')}",
                        text_color=COLORS["text_secondary"],
                        font=font_for("small"),
                    ).grid(row=0, column=1, padx=12, pady=11, sticky="e")
        else:
            ctk.CTkLabel(
                frame,
                text="No manifest files listed.",
                text_color=COLORS["text_muted"],
            ).grid(row=3, column=0, columnspan=2, padx=8, pady=12, sticky="w")
        ctk.CTkLabel(
            frame,
            text=f"Last modified  {status.get('file_modified', 'unknown')}",
            text_color=COLORS["text_muted"],
            font=font_for("small"),
        ).grid(
            row=len(manifests) + 3 if isinstance(manifests, list) else 4,
            column=0,
            columnspan=2,
            padx=8,
            pady=(14, 8),
            sticky="w",
        )

    @staticmethod
    def _show_details_error(frame: ctk.CTkScrollableFrame, message: str) -> None:
        if not frame.winfo_exists():
            return
        for child in frame.winfo_children():
            child.destroy()
        ctk.CTkLabel(
            frame,
            text=message,
            text_color=COLORS["error"],
            wraplength=600,
        ).grid(row=0, column=0, padx=12, pady=16, sticky="w")

    @staticmethod
    def _format_size(value: Any) -> str:
        if not isinstance(value, int):
            return "unknown"
        units = ("B", "KB", "MB", "GB", "TB")
        size = float(value)
        for unit in units:
            if size < 1024 or unit == units[-1]:
                return f"{size:.1f} {unit}"
            size /= 1024
        return f"{size:.1f} TB"

    def _download(self, app_id: str, kind: str) -> None:
        if self.client is None:
            return
        extension = ".zip" if kind == "manifest" else ".lua"
        filename = f"{app_id}{extension}"
        destination = filedialog.asksaveasfilename(
            title=f"Save {kind}",
            initialfile=filename,
            defaultextension=extension,
            filetypes=[("ZIP archive", "*.zip")]
            if kind == "manifest"
            else [("Lua file", "*.lua")],
        )
        if not destination:
            return
        download = (
            self.client.download_manifest
            if kind == "manifest"
            else self.client.download_lua
        )
        self.status_label.configure(
            text=f"Downloading {filename}…",
            text_color=COLORS["text_secondary"],
        )

        def save_file() -> Path:
            data = download(app_id)
            output_path = Path(destination)
            output_path.write_bytes(data)
            return output_path

        self._submit(
            save_file,
            lambda output_path: self._set_status(
                f"Saved {output_path}", "success"
            ),
            on_error=lambda error: self._set_status(str(error), "error"),
        )

    def _save_key(self, value: str) -> None:
        value = value.strip()
        if not value:
            if self.api_key_page is not None:
                self.api_key_page.set_status("Paste an API key first.")
            return
        if self._key_verification_running:
            return
        candidate = HubcapApiClient(value)
        self._key_verification_running = True
        if self.api_key_page is not None:
            self.api_key_page.set_busy(True)
            self.api_key_page.set_status(
                "Verifying key with HubcapDB…", "text_secondary"
            )
        self._submit(
            candidate.get_user_stats,
            lambda _result: self._key_check_complete(candidate, value),
            on_error=self._key_check_failed,
        )

    def _key_check_complete(self, client: HubcapApiClient, value: str) -> None:
        try:
            keyring.set_password(SERVICE_NAME, KEY_NAME, value)
        except keyring.errors.KeyringError as exc:
            self._finish_key_verification()
            if self.api_key_page is not None:
                self.api_key_page.set_status(
                    f"Could not save key securely: {exc}", "error"
                )
            return
        self.api_key = value
        self.client = client
        self._finish_key_verification()
        self._set_connection_status(True)
        self.show_browse()
        self._load_games()

    def _key_check_failed(self, error: Exception) -> None:
        self._finish_key_verification()
        if self.api_key_page is not None:
            message = (
                str(error)
                if isinstance(error, (HubcapApiError, ValueError))
                else "Could not verify API key."
            )
            self.api_key_page.set_status(message, "error")

    def _finish_key_verification(self) -> None:
        self._key_verification_running = False
        if self.api_key_page is not None:
            self.api_key_page.set_busy(False)

    def _remove_key(self) -> None:
        if self._key_verification_running:
            return
        try:
            keyring.delete_password(SERVICE_NAME, KEY_NAME)
        except keyring.errors.PasswordDeleteError:
            pass
        except keyring.errors.KeyringError as exc:
            if self.api_key_page is not None:
                self.api_key_page.set_status(f"Could not remove key: {exc}", "error")
            return
        self.api_key = ""
        self.client = None
        if self.api_key_page is not None:
            self.api_key_page.clear_key()
            self.api_key_page.set_status("Saved API key removed.", "success")
        self._set_connection_status(False)

    def _set_connection_status(self, connected: bool) -> None:
        self.connection_status.configure(
            text="●  Key saved" if connected else "●  Setup required",
            text_color=COLORS["success"] if connected else COLORS["warning"],
        )

    def _make_client(self) -> None:
        self.client = HubcapApiClient(self.api_key)

    def _submit(
        self,
        task: Callable[[], T],
        on_success: Callable[[T], None],
        *,
        on_error: Callable[[Exception], None] | None = None,
    ) -> None:
        future = self.executor.submit(task)

        def completed(done: Future[T]) -> None:
            if self._closing:
                return
            try:
                result = done.result()
            except Exception as exc:
                callback = on_error or self._show_error

                def report_error(error: Exception = exc) -> None:
                    callback(error)

                self._ui_callbacks.put(report_error)
            else:

                def report_success(value: T = result) -> None:
                    on_success(value)

                self._ui_callbacks.put(report_success)

        future.add_done_callback(completed)

    def _drain_ui_callbacks(self) -> None:
        if self._closing:
            return
        self.after(40, self._drain_ui_callbacks)
        while True:
            try:
                callback = self._ui_callbacks.get_nowait()
            except Empty:
                break
            callback()

    def _show_error(self, error: Exception) -> None:
        message = (
            str(error)
            if isinstance(error, (HubcapApiError, ValueError))
            else "Unexpected error."
        )
        if hasattr(self, "status_label") and self.status_label.winfo_exists():
            self.status_label.configure(
                text=message,
                text_color=COLORS["error"],
            )
        elif self.api_key_page is not None and self.api_key_page.winfo_exists():
            self.api_key_page.set_status(message, "error")

    def _set_status(self, message: str, kind: str = "text_secondary") -> None:
        if hasattr(self, "status_label") and self.status_label.winfo_exists():
            self.status_label.configure(
                text=message,
                text_color=COLORS.get(kind, COLORS["text_secondary"]),
            )
        elif self.api_key_page is not None and self.api_key_page.winfo_exists():
            self.api_key_page.set_status(message, kind)

    def _next_page(self) -> None:
        if self._games_request_in_flight:
            return
        if (self.page + 1) * DEFAULT_PAGE_SIZE < self.total_games:
            self._load_games(requested_page=self.page + 1)

    def _previous_page(self) -> None:
        if not self._games_request_in_flight and self.page > 0:
            self._load_games(requested_page=self.page - 1)

    def _hide_browse_widgets(self) -> None:
        if self._layout_callback_id is not None:
            self.after_cancel(self._layout_callback_id)
            self._layout_callback_id = None
        if self._visible_thumbnail_callback_id is not None:
            self.after_cancel(self._visible_thumbnail_callback_id)
            self._visible_thumbnail_callback_id = None
        for widget in self._browse_grid_widgets:
            widget.grid_remove()
        for widget, _placement in self._browse_place_widgets:
            widget.place_forget()

    def _close(self) -> None:
        self._closing = True
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.destroy()


def main() -> None:
    """Start the desktop application."""
    app = HubcapDesktopApp()
    app.mainloop()
