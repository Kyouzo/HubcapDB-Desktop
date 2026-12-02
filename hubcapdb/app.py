"""CustomTkinter interface for browsing HubcapDB."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from queue import Empty, Queue
from tkinter import filedialog
from typing import Any, TypeVar

import customtkinter as ctk  # type: ignore[import-untyped]
import keyring
from PIL import Image

from hubcapdb.api import DEFAULT_PAGE_SIZE, HubcapApiClient, HubcapApiError
from hubcapdb.thumbnails import fetch_thumbnail

SERVICE_NAME = "HubcapDB-Desktop"
KEY_NAME = "api_key"
COLORS = {
    "background": "#0b0f14",
    "sidebar": "#10161e",
    "panel": "#151d27",
    "panel_alt": "#111821",
    "border": "#263241",
    "text": "#e6edf3",
    "muted": "#8b949e",
    "accent": "#66c0f4",
    "success": "#3fb950",
    "warning": "#d29922",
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


class HubcapDesktopApp(ctk.CTk):  # type: ignore[misc]
    """Desktop library browser using HubcapDB's official API."""

    def __init__(self) -> None:
        super().__init__()
        self.title("HubcapDB Desktop")
        self.geometry("1280x820")
        self.minsize(1024, 680)
        self.configure(fg_color=COLORS["background"])
        self.icon_path = Path(__file__).resolve().parents[1] / "assets" / "app_icon.ico"
        if self.icon_path.is_file():
            self.iconbitmap(default=str(self.icon_path))
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.executor = ThreadPoolExecutor(max_workers=4)
        self._ui_callbacks: Queue[Callable[[], None]] = Queue()
        self._closing = False
        self.api_key = keyring.get_password(SERVICE_NAME, KEY_NAME) or ""
        self.client: HubcapApiClient | None = None
        self.games: list[dict[str, Any]] = []
        self.game_cards: list[ctk.CTkFrame] = []
        self.card_images: dict[str, ctk.CTkImage] = {}
        self.detail_windows: dict[str, ctk.CTkToplevel] = {}
        self.page = 0
        self.total_games = 0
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
            fg_color=COLORS["sidebar"],
            border_width=0,
        )
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_columnconfigure(0, weight=1)
        sidebar.grid_rowconfigure(5, weight=1)
        brand = ctk.CTkFrame(sidebar, fg_color="transparent")
        brand.grid(row=0, column=0, padx=20, pady=(26, 4), sticky="ew")
        ctk.CTkLabel(
            brand,
            text="H",
            width=38,
            height=38,
            corner_radius=10,
            fg_color=COLORS["accent"],
            text_color="#07111a",
            font=ctk.CTkFont(size=22, weight="bold"),
        ).pack(side="left", padx=(0, 10))
        ctk.CTkLabel(
            brand,
            text="HUBCAPDB",
            font=ctk.CTkFont(size=18, weight="bold"),
            text_color=COLORS["text"],
        ).pack(side="left")
        ctk.CTkLabel(
            sidebar,
            text="STEAM LIBRARY EXPLORER",
            text_color=COLORS["muted"],
            font=ctk.CTkFont(size=10, weight="bold"),
        ).grid(row=1, column=0, padx=22, pady=(0, 26), sticky="w")
        ctk.CTkLabel(
            sidebar,
            text="WORKSPACE",
            text_color="#667383",
            font=ctk.CTkFont(size=10, weight="bold"),
        ).grid(row=2, column=0, padx=18, pady=(0, 8), sticky="w")
        self.nav_library = ctk.CTkButton(
            sidebar,
            text="▦   Game library",
            anchor="w",
            height=42,
            corner_radius=9,
            fg_color="transparent",
            hover_color="#1a2634",
            text_color="#b8c5d3",
            command=self.show_browse,
        )
        self.nav_library.grid(row=3, column=0, padx=10, pady=3, sticky="ew")
        self.nav_settings = ctk.CTkButton(
            sidebar,
            text="⚙   API key",
            anchor="w",
            height=42,
            corner_radius=9,
            fg_color="transparent",
            hover_color="#1a2634",
            text_color="#b8c5d3",
            command=self.show_settings,
        )
        self.nav_settings.grid(row=4, column=0, padx=10, pady=3, sticky="ew")
        connection = ctk.CTkFrame(
            sidebar,
            fg_color=COLORS["panel_alt"],
            corner_radius=10,
            border_width=1,
            border_color=COLORS["border"],
        )
        connection.grid(row=5, column=0, padx=14, pady=16, sticky="sew")
        ctk.CTkLabel(
            connection,
            text="API CONNECTION",
            text_color=COLORS["muted"],
            font=ctk.CTkFont(size=10, weight="bold"),
        ).pack(anchor="w", padx=12, pady=(12, 4))
        connected = bool(self.api_key)
        self.connection_status = ctk.CTkLabel(
            connection,
            text="●  Key saved" if connected else "●  Setup required",
            text_color=COLORS["success"] if connected else COLORS["warning"],
            font=ctk.CTkFont(size=12, weight="bold"),
        )
        self.connection_status.pack(anchor="w", padx=12)
        ctk.CTkLabel(
            connection,
            text="Stored in Windows Credential Manager",
            text_color="#718092",
            font=ctk.CTkFont(size=10),
            wraplength=170,
            justify="left",
        ).pack(anchor="w", padx=12, pady=(4, 12))

        self.page_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.page_frame.grid(row=0, column=1, padx=30, pady=26, sticky="nsew")
        self.page_frame.grid_columnconfigure(0, weight=1)
        self.page_frame.grid_rowconfigure(4, weight=1)

    def _set_active_nav(self, page: str) -> None:
        for button, selected in (
            (self.nav_library, page == "library"),
            (self.nav_settings, page == "settings"),
        ):
            button.configure(
                fg_color="#1b2b3c" if selected else "transparent",
                text_color=COLORS["accent"] if selected else "#b8c5d3",
            )

    def show_browse(self) -> None:
        self._clear_page()
        self.page_frame.grid_rowconfigure(4, weight=1)
        self._set_active_nav("library")
        header = ctk.CTkFrame(self.page_frame, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 18))
        header.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            header,
            text="LIBRARY  /  DISCOVER",
            text_color=COLORS["accent"],
            font=ctk.CTkFont(size=10, weight="bold"),
        ).grid(row=0, column=0, sticky="w", pady=(0, 5))
        ctk.CTkLabel(
            header,
            text="Browse games",
            font=ctk.CTkFont(size=30, weight="bold"),
            text_color=COLORS["text"],
        ).grid(row=1, column=0, sticky="w")
        ctk.CTkLabel(
            header,
            text="Search the catalog and inspect available manifests.",
            text_color=COLORS["muted"],
            font=ctk.CTkFont(size=13),
        ).grid(row=2, column=0, sticky="w", pady=(4, 0))

        stats = ctk.CTkFrame(
            self.page_frame,
            fg_color=COLORS["panel"],
            corner_radius=12,
            border_width=1,
            border_color=COLORS["border"],
        )
        stats.grid(row=1, column=0, sticky="ew", pady=(0, 16))
        stats.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(
            stats,
            text="CATALOG",
            text_color=COLORS["muted"],
            font=ctk.CTkFont(size=10, weight="bold"),
        ).grid(row=0, column=0, padx=(16, 8), pady=(12, 2), sticky="w")
        self.count_label = ctk.CTkLabel(
            stats,
            text="—",
            text_color=COLORS["text"],
            font=ctk.CTkFont(size=22, weight="bold"),
        )
        self.count_label.grid(row=1, column=0, padx=(16, 18), pady=(0, 12), sticky="w")
        ctk.CTkLabel(
            stats,
            text="Library entries available through HubcapDB",
            text_color=COLORS["muted"],
            font=ctk.CTkFont(size=12),
        ).grid(row=0, column=1, rowspan=2, padx=8, sticky="w")

        controls = ctk.CTkFrame(
            self.page_frame,
            fg_color=COLORS["panel"],
            corner_radius=12,
            border_width=1,
            border_color=COLORS["border"],
        )
        controls.grid(row=2, column=0, sticky="ew", pady=(0, 14))
        controls.grid_columnconfigure(0, weight=1)
        self.search_entry = ctk.CTkEntry(
            controls,
            placeholder_text="Search by game name or App ID",
            height=40,
            corner_radius=9,
            border_color=COLORS["border"],
        )
        self.search_entry.grid(row=0, column=0, padx=(12, 8), pady=(12, 8), sticky="ew")
        self.search_entry.bind("<Return>", lambda _event: self._search())
        ctk.CTkButton(
            controls,
            text="Search",
            width=92,
            height=40,
            corner_radius=9,
            command=self._search,
        ).grid(row=0, column=1, padx=(0, 8), pady=(12, 8))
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
            corner_radius=9,
            fg_color=COLORS["panel_alt"],
            button_color="#26394d",
        )
        self.sort_menu.grid(row=0, column=2, padx=(0, 12), pady=(12, 8))
        self.type_menu = ctk.CTkOptionMenu(
            controls,
            values=["All app types", "Games", "Applications", "Music"],
            command=lambda _value: self._search(),
            width=165,
            height=36,
            corner_radius=9,
            fg_color=COLORS["panel_alt"],
            button_color="#26394d",
        )
        self.type_menu.grid(row=1, column=0, padx=12, pady=(0, 12), sticky="w")
        self.adult_switch = ctk.CTkSwitch(
            controls,
            text="Include adult",
            command=self._search,
            progress_color=COLORS["accent"],
        )
        self.adult_switch.grid(row=1, column=1, padx=8, pady=(0, 12))
        ctk.CTkButton(
            controls,
            text="Reset filters",
            width=110,
            height=36,
            corner_radius=9,
            fg_color="transparent",
            border_width=1,
            border_color=COLORS["border"],
            hover_color="#202a36",
            command=self._reset_filters,
        ).grid(row=1, column=2, padx=(0, 12), pady=(0, 12), sticky="e")

        result_header = ctk.CTkFrame(self.page_frame, fg_color="transparent")
        result_header.grid(row=3, column=0, sticky="ew", pady=(0, 8))
        result_header.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            result_header,
            text="Games",
            text_color=COLORS["text"],
            font=ctk.CTkFont(size=17, weight="bold"),
        ).grid(row=0, column=0, sticky="w")
        self.results_summary = ctk.CTkLabel(
            result_header,
            text="",
            text_color=COLORS["muted"],
            font=ctk.CTkFont(size=12),
        )
        self.results_summary.grid(row=0, column=1, sticky="e")

        self.results = ctk.CTkScrollableFrame(
            self.page_frame,
            fg_color="transparent",
            corner_radius=0,
            scrollbar_button_color="#35465a",
        )
        self.results.grid(row=4, column=0, sticky="nsew")
        self.results.bind("<Configure>", self._layout_cards, add="+")
        footer = ctk.CTkFrame(self.page_frame, fg_color="transparent")
        footer.grid(row=5, column=0, sticky="ew", pady=(10, 0))
        self.page_label = ctk.CTkLabel(footer, text="", text_color=COLORS["muted"])
        self.page_label.pack(side="left")
        self.previous_button = ctk.CTkButton(
            footer,
            text="←  Previous",
            width=116,
            height=36,
            corner_radius=9,
            fg_color=COLORS["panel"],
            hover_color="#202a36",
            border_width=1,
            border_color=COLORS["border"],
            command=self._previous_page,
        )
        self.previous_button.pack(side="right", padx=(8, 0))
        self.next_button = ctk.CTkButton(
            footer,
            text="Next  →",
            width=116,
            height=36,
            corner_radius=9,
            command=self._next_page,
        )
        self.next_button.pack(side="right")
        self.status_label = ctk.CTkLabel(
            self.page_frame,
            text="",
            anchor="w",
            text_color=COLORS["warning"],
            font=ctk.CTkFont(size=12),
        )
        self.status_label.grid(row=6, column=0, sticky="ew", pady=(8, 0))

    def _reset_filters(self) -> None:
        self.search_entry.delete(0, "end")
        self.type_menu.set("All app types")
        self.sort_menu.set("Recently updated")
        self.adult_switch.deselect()
        self._search()

    def show_settings(self) -> None:
        self._clear_page()
        self.page_frame.grid_rowconfigure(4, weight=0)
        self._set_active_nav("settings")
        ctk.CTkLabel(
            self.page_frame,
            text="SETTINGS  /  ACCOUNT",
            text_color=COLORS["accent"],
            font=ctk.CTkFont(size=10, weight="bold"),
        ).grid(row=0, column=0, sticky="w", pady=(0, 5))
        ctk.CTkLabel(
            self.page_frame,
            text="Connection settings",
            font=ctk.CTkFont(size=30, weight="bold"),
            text_color=COLORS["text"],
        ).grid(row=1, column=0, sticky="w")
        ctk.CTkLabel(
            self.page_frame,
            text="Manage the API key used to access your library.",
            text_color=COLORS["muted"],
        ).grid(row=2, column=0, sticky="w", pady=(4, 18))
        panel = ctk.CTkFrame(
            self.page_frame,
            fg_color=COLORS["panel"],
            corner_radius=14,
            border_width=1,
            border_color=COLORS["border"],
        )
        panel.grid(row=3, column=0, sticky="new")
        panel.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            panel,
            text="HubcapDB API key",
            font=ctk.CTkFont(size=19, weight="bold"),
            text_color=COLORS["text"],
        ).grid(row=0, column=0, padx=22, pady=(22, 4), sticky="w")
        ctk.CTkLabel(
            panel,
            text=(
                "Paste your key below. It stays in Windows Credential Manager "
                "and is sent only to HubcapDB."
            ),
            text_color=COLORS["muted"],
            wraplength=680,
            justify="left",
        ).grid(row=1, column=0, padx=22, pady=(0, 18), sticky="w")
        self.key_entry = ctk.CTkEntry(
            panel,
            placeholder_text="Paste API key…",
            show="•",
            height=44,
            corner_radius=9,
            border_color=COLORS["border"],
        )
        self.key_entry.grid(row=2, column=0, padx=22, pady=(0, 12), sticky="ew")
        if self.api_key:
            self.key_entry.insert(0, self.api_key)
        buttons = ctk.CTkFrame(panel, fg_color="transparent")
        buttons.grid(row=3, column=0, padx=22, pady=(0, 18), sticky="w")
        ctk.CTkButton(
            buttons,
            text="Save and verify",
            height=38,
            corner_radius=9,
            command=self._save_key,
        ).pack(side="left", padx=(0, 9))
        ctk.CTkButton(
            buttons,
            text="Remove saved key",
            height=38,
            corner_radius=9,
            fg_color="transparent",
            border_width=1,
            border_color=COLORS["border"],
            hover_color="#202a36",
            command=self._remove_key,
        ).pack(side="left")
        ctk.CTkLabel(
            panel,
            text="🔒  Key stored locally. Never include it in screenshots or commits.",
            text_color="#718092",
            font=ctk.CTkFont(size=11),
        ).grid(row=4, column=0, padx=22, pady=(0, 18), sticky="w")
        self.settings_status = ctk.CTkLabel(
            self.page_frame,
            text="",
            anchor="w",
            text_color=COLORS["warning"],
            font=ctk.CTkFont(size=12),
        )
        self.settings_status.grid(row=4, column=0, sticky="ew", pady=(10, 0))

    def _search(self) -> None:
        self.page = 0
        self._load_games()

    def _load_games(self) -> None:
        client = self.client
        if client is None:
            self.status_label.configure(text="Add your API key in API Key settings.")
            return
        app_types = APP_TYPE_FILTERS[self.type_menu.get()]
        search = self.search_entry.get().strip()
        sort_by = SORT_OPTIONS[self.sort_menu.get()]
        include_adult = bool(self.adult_switch.get())
        self.status_label.configure(text="Loading library…")
        page = self.page
        self._submit(
            lambda: client.list_games(
                search=search,
                app_types=app_types,
                include_adult=include_adult,
                sort_by=sort_by,
                limit=DEFAULT_PAGE_SIZE,
                offset=page * DEFAULT_PAGE_SIZE,
            ),
            self._show_games,
        )

    def _show_games(self, payload: dict[str, Any]) -> None:
        self.games = [g for g in payload.get("games", []) if isinstance(g, dict)]
        self.total_games = int(payload.get("total_count", 0))
        for child in self.results.winfo_children():
            child.destroy()
        self.game_cards.clear()
        self.card_images.clear()
        self.count_label.configure(text=f"{self.total_games:,}")
        self.results_summary.configure(
            text=f"{len(self.games)} shown  ·  {self.total_games:,} total"
        )
        page_count = max(
            1, (self.total_games + DEFAULT_PAGE_SIZE - 1) // DEFAULT_PAGE_SIZE
        )
        self.page_label.configure(text=f"Page {self.page + 1} of {page_count}")
        self.previous_button.configure(state="normal" if self.page else "disabled")
        self.next_button.configure(
            state="normal"
            if (self.page + 1) * DEFAULT_PAGE_SIZE < self.total_games
            else "disabled"
        )
        self.status_label.configure(text="")
        if not self.games:
            ctk.CTkLabel(
                self.results,
                text="No games found\nTry changing your search or filters.",
                text_color=COLORS["muted"],
                font=ctk.CTkFont(size=15),
                justify="center",
                height=180,
            ).grid(row=0, column=0, padx=16, pady=24, sticky="ew")
            return
        for index, game in enumerate(self.games):
            self._add_game_card(index, game)

    def _add_game_card(self, index: int, game: dict[str, Any]) -> None:
        card = ctk.CTkFrame(
            self.results,
            fg_color=COLORS["panel"],
            corner_radius=12,
            border_width=1,
            border_color=COLORS["border"],
        )
        self.game_cards.append(card)
        card.grid_columnconfigure(0, weight=1)
        name = str(game.get("game_name") or "Unknown title")
        app_id = str(game.get("game_id") or "")
        image_label = ctk.CTkLabel(
            card,
            text="Loading thumbnail…",
            height=140,
            corner_radius=8,
            fg_color=COLORS["panel_alt"],
            text_color=COLORS["muted"],
        )
        image_label.grid(row=0, column=0, padx=8, pady=(8, 0), sticky="ew")
        image_url = game.get("header_image")
        if isinstance(image_url, str) and image_url:
            self._load_thumbnail(app_id, image_url, image_label)
        else:
            image_label.configure(text="Thumbnail unavailable")
        ctk.CTkLabel(
            card,
            text=name,
            font=ctk.CTkFont(size=15, weight="bold"),
            anchor="w",
            justify="left",
            wraplength=300,
        ).grid(row=1, column=0, padx=14, pady=(10, 8), sticky="ew")
        ctk.CTkLabel(
            card,
            text=f"APP ID  {app_id}   ·   {str(game.get('app_type', 'game')).upper()}",
            text_color=COLORS["muted"],
            anchor="w",
            font=ctk.CTkFont(size=10, weight="bold"),
        ).grid(row=2, column=0, padx=14, pady=(0, 8), sticky="ew")
        ctk.CTkLabel(
            card,
            text=self._manifest_summary(game),
            text_color="#b7c3d0",
            anchor="w",
            wraplength=300,
        ).grid(row=3, column=0, padx=14, pady=(0, 10), sticky="ew")
        ctk.CTkButton(
            card,
            text="View details   →",
            height=36,
            corner_radius=8,
            command=lambda selected=game: self._open_details(selected),
        ).grid(row=4, column=0, padx=14, pady=(0, 14), sticky="ew")
        self._layout_cards()

    def _layout_cards(self, _event: Any = None) -> None:
        if not hasattr(self, "results"):
            return
        width = max(self.results.winfo_width(), 320)
        columns = max(1, min(3, (width - 20) // 480))
        for column in range(3):
            self.results.grid_columnconfigure(
                column, weight=1 if column < columns else 0
            )
        for index, card in enumerate(self.game_cards):
            card.grid(
                row=index // columns,
                column=index % columns,
                padx=7,
                pady=7,
                sticky="nsew",
            )

    def _load_thumbnail(self, app_id: str, url: str, label: ctk.CTkLabel) -> None:
        self._submit(
            lambda: fetch_thumbnail(url),
            lambda image: self._display_thumbnail(app_id, label, image),
            on_error=lambda _error: self._set_thumbnail_placeholder(
                label, "Thumbnail unavailable"
            ),
        )

    def _display_thumbnail(
        self, app_id: str, label: ctk.CTkLabel, image: Image.Image
    ) -> None:
        if not label.winfo_exists():
            return
        image_width = max(280, min(520, label.master.winfo_width() - 24))
        image_height = max(140, round(image_width * image.height / image.width))
        thumbnail = ctk.CTkImage(
            light_image=image,
            dark_image=image,
            size=(image_width, image_height),
        )
        self.card_images[app_id] = thumbnail
        label.configure(image=thumbnail, text="", height=image_height)

    @staticmethod
    def _set_thumbnail_placeholder(label: ctk.CTkLabel, message: str) -> None:
        if label.winfo_exists():
            label.configure(image=None, text=message)

    @staticmethod
    def _manifest_summary(game: dict[str, Any]) -> str:
        available = (
            "Manifest available" if game.get("manifest_available") else "No manifest"
        )
        size = game.get("manifest_size")
        size_text = f"{size:,} bytes" if isinstance(size, int) else "Size unavailable"
        updated = (
            game.get("manifest_updated")
            or game.get("uploaded_date")
            or "Date unavailable"
        )
        return f"{available}  ·  {size_text}\nUpdated {updated}"

    def _open_details(self, game: dict[str, Any]) -> None:
        client = self.client
        if client is None:
            return
        app_id = str(game.get("game_id") or "")
        if not app_id.isdecimal():
            self.status_label.configure(text="Game has an invalid App ID.")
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
            font=ctk.CTkFont(size=22, weight="bold"),
            anchor="w",
        ).grid(row=0, column=0, padx=20, pady=(20, 4), sticky="ew")
        ctk.CTkLabel(
            window,
            text=f"App ID {app_id}  ·  {game.get('app_type', 'game')}",
            text_color="#8b949e",
            anchor="w",
        ).grid(row=1, column=0, padx=20, pady=(0, 12), sticky="ew")
        details = ctk.CTkScrollableFrame(
            window,
            fg_color="transparent",
            corner_radius=0,
            scrollbar_button_color="#35465a",
        )
        details.grid(row=2, column=0, padx=20, pady=8, sticky="nsew")
        ctk.CTkLabel(
            details,
            text="Loading status and manifest contents…",
            text_color=COLORS["muted"],
        ).grid(row=0, column=0, columnspan=2, padx=8, pady=16, sticky="w")
        action_row = ctk.CTkFrame(window, fg_color="transparent")
        action_row.grid(row=3, column=0, padx=20, pady=(8, 18), sticky="ew")
        ctk.CTkButton(
            action_row,
            text="Download ZIP",
            command=lambda: self._download(app_id, "manifest"),
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            action_row,
            text="Download Lua",
            fg_color=COLORS["panel"],
            hover_color="#202a36",
            border_width=1,
            border_color=COLORS["border"],
            command=lambda: self._download(app_id, "lua"),
        ).pack(side="left")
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
                fg_color=COLORS["panel"],
                corner_radius=10,
                border_width=1,
                border_color=COLORS["border"],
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
                text_color=COLORS["muted"],
                font=ctk.CTkFont(size=9, weight="bold"),
            ).pack(anchor="w", padx=11, pady=(11, 3))
            ctk.CTkLabel(
                tile,
                text=value,
                text_color=COLORS["accent"] if index == 0 else COLORS["text"],
                font=ctk.CTkFont(size=14, weight="bold"),
            ).pack(anchor="w", padx=11, pady=(0, 11))
        ctk.CTkLabel(
            frame,
            text="MANIFEST CONTENTS",
            text_color=COLORS["muted"],
            font=ctk.CTkFont(size=10, weight="bold"),
        ).grid(row=2, column=0, columnspan=2, padx=8, pady=(0, 8), sticky="w")
        if isinstance(manifests, list) and manifests:
            for index, manifest in enumerate(manifests, start=3):
                if isinstance(manifest, dict):
                    row = ctk.CTkFrame(
                        frame,
                        fg_color=COLORS["panel_alt"],
                        corner_radius=8,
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
                        text_color=COLORS["accent"],
                        font=ctk.CTkFont(size=11, weight="bold"),
                    ).grid(row=0, column=0, padx=12, pady=11, sticky="w")
                    ctk.CTkLabel(
                        row,
                        text=f"Manifest ID  {manifest.get('manifest_id', '?')}",
                        text_color="#c3cfdb",
                        font=ctk.CTkFont(size=11),
                    ).grid(row=0, column=1, padx=12, pady=11, sticky="e")
        else:
            ctk.CTkLabel(
                frame,
                text="No manifest files listed.",
                text_color=COLORS["muted"],
            ).grid(row=3, column=0, columnspan=2, padx=8, pady=12, sticky="w")
        ctk.CTkLabel(
            frame,
            text=f"Last modified  {status.get('file_modified', 'unknown')}",
            text_color="#718092",
            font=ctk.CTkFont(size=11),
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
            text_color=COLORS["warning"],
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
        self.status_label.configure(text=f"Downloading {filename}…")

        def save_file() -> Path:
            data = download(app_id)
            output_path = Path(destination)
            output_path.write_bytes(data)
            return output_path

        self._submit(
            save_file,
            lambda output_path: self._set_status(f"Saved {output_path}"),
            on_error=lambda error: self._set_status(str(error)),
        )

    def _save_key(self) -> None:
        value = self.key_entry.get().strip()
        if not value:
            self.settings_status.configure(text="Paste an API key first.")
            return
        try:
            keyring.set_password(SERVICE_NAME, KEY_NAME, value)
        except keyring.errors.KeyringError as exc:
            self.settings_status.configure(text=f"Could not save key securely: {exc}")
            return
        self.api_key = value
        self._make_client()
        self.settings_status.configure(text="Key saved. Checking it with HubcapDB…")
        client = self.client
        self._submit(
            lambda: client.get_user_stats() if client else {},
            lambda _result: self._key_check_complete(),
            on_error=lambda error: self._set_status(str(error)),
        )

    def _key_check_complete(self) -> None:
        self._set_connection_status(True)
        self.show_browse()
        self._load_games()

    def _remove_key(self) -> None:
        try:
            keyring.delete_password(SERVICE_NAME, KEY_NAME)
        except keyring.errors.PasswordDeleteError:
            pass
        except keyring.errors.KeyringError as exc:
            self.settings_status.configure(text=f"Could not remove key: {exc}")
            return
        self.api_key = ""
        self.client = None
        self.key_entry.delete(0, "end")
        self._set_connection_status(False)
        self.settings_status.configure(text="Saved API key removed.")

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
            self.status_label.configure(text=message)
        elif hasattr(self, "settings_status") and self.settings_status.winfo_exists():
            self.settings_status.configure(text=message)

    def _set_status(self, message: str) -> None:
        if hasattr(self, "status_label") and self.status_label.winfo_exists():
            self.status_label.configure(text=message)
        elif hasattr(self, "settings_status") and self.settings_status.winfo_exists():
            self.settings_status.configure(text=message)

    def _next_page(self) -> None:
        if (self.page + 1) * DEFAULT_PAGE_SIZE < self.total_games:
            self.page += 1
            self._load_games()

    def _previous_page(self) -> None:
        if self.page > 0:
            self.page -= 1
            self._load_games()

    def _clear_page(self) -> None:
        for child in self.page_frame.winfo_children():
            child.destroy()

    def _close(self) -> None:
        self._closing = True
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.destroy()


def main() -> None:
    """Start the desktop application."""
    app = HubcapDesktopApp()
    app.mainloop()
