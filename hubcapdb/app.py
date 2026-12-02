"""CustomTkinter interface for browsing HubcapDB."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from tkinter import filedialog
from typing import Any, TypeVar

import customtkinter as ctk  # type: ignore[import-untyped]
import keyring
from PIL import Image

from hubcapdb.api import DEFAULT_PAGE_SIZE, HubcapApiClient, HubcapApiError
from hubcapdb.thumbnails import fetch_thumbnail

SERVICE_NAME = "HubcapDB-Desktop"
KEY_NAME = "api_key"
T = TypeVar("T")


class HubcapDesktopApp(ctk.CTk):  # type: ignore[misc]
    """Desktop library browser using HubcapDB's official API."""

    def __init__(self) -> None:
        super().__init__()
        self.title("HubcapDB Desktop")
        self.geometry("1180x760")
        self.minsize(900, 600)
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.executor = ThreadPoolExecutor(max_workers=4)
        self._closing = False
        self.api_key = keyring.get_password(SERVICE_NAME, KEY_NAME) or ""
        self.client: HubcapApiClient | None = None
        self.games: list[dict[str, Any]] = []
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

    def _build_shell(self) -> None:
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        sidebar = ctk.CTkFrame(self, width=190, corner_radius=0)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_rowconfigure(3, weight=1)
        ctk.CTkLabel(
            sidebar,
            text="HUBCAPDB",
            font=ctk.CTkFont(size=22, weight="bold"),
        ).grid(row=0, column=0, padx=20, pady=(28, 4), sticky="w")
        ctk.CTkLabel(
            sidebar,
            text="Steam library explorer",
            text_color="#8b949e",
        ).grid(row=1, column=0, padx=20, pady=(0, 24), sticky="w")
        ctk.CTkButton(
            sidebar, text="Game library", anchor="w", command=self.show_browse
        ).grid(row=2, column=0, padx=14, pady=5, sticky="ew")
        ctk.CTkButton(
            sidebar,
            text="API key",
            anchor="w",
            fg_color="transparent",
            command=self.show_settings,
        ).grid(row=4, column=0, padx=14, pady=5, sticky="ew")
        ctk.CTkLabel(
            sidebar,
            text="Uses HubcapDB REST API",
            text_color="#6e7681",
            font=ctk.CTkFont(size=11),
        ).grid(row=5, column=0, padx=18, pady=(0, 18), sticky="w")

        self.page_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.page_frame.grid(row=0, column=1, padx=24, pady=22, sticky="nsew")
        self.page_frame.grid_columnconfigure(0, weight=1)
        self.page_frame.grid_rowconfigure(2, weight=1)

    def show_browse(self) -> None:
        self._clear_page()
        header = ctk.CTkFrame(self.page_frame, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        header.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            header,
            text="Game Library",
            font=ctk.CTkFont(size=28, weight="bold"),
        ).grid(row=0, column=0, sticky="w")
        self.count_label = ctk.CTkLabel(header, text="Connect an API key to browse")
        self.count_label.grid(row=0, column=1, sticky="e")

        controls = ctk.CTkFrame(self.page_frame)
        controls.grid(row=1, column=0, sticky="ew", pady=(0, 14))
        controls.grid_columnconfigure(0, weight=1)
        self.search_entry = ctk.CTkEntry(
            controls,
            placeholder_text="Search game name or App ID",
            height=38,
        )
        self.search_entry.grid(row=0, column=0, padx=(12, 8), pady=12, sticky="ew")
        self.search_entry.bind("<Return>", lambda _event: self._search())
        self.type_menu = ctk.CTkOptionMenu(
            controls,
            values=["All types", "game", "application", "music"],
            command=lambda _value: self._search(),
            width=145,
        )
        self.type_menu.grid(row=0, column=1, padx=8, pady=12)
        self.sort_menu = ctk.CTkOptionMenu(
            controls,
            values=[
                "updated",
                "updated_newest",
                "updated_oldest",
                "date_newest",
                "date_oldest",
                "name",
                "name_desc",
                "popular",
                "trending",
            ],
            command=lambda _value: self._search(),
            width=150,
        )
        self.sort_menu.grid(row=0, column=2, padx=8, pady=12)
        self.adult_switch = ctk.CTkSwitch(
            controls,
            text="Include adult",
            command=self._search,
        )
        self.adult_switch.grid(row=0, column=3, padx=(8, 12), pady=12)

        self.results = ctk.CTkScrollableFrame(self.page_frame, label_text="Results")
        self.results.grid(row=2, column=0, sticky="nsew")
        self.results.grid_columnconfigure((0, 1, 2), weight=1)
        footer = ctk.CTkFrame(self.page_frame, fg_color="transparent")
        footer.grid(row=3, column=0, sticky="ew", pady=(12, 0))
        self.page_label = ctk.CTkLabel(footer, text="")
        self.page_label.pack(side="left")
        self.previous_button = ctk.CTkButton(
            footer, text="Previous", width=100, command=self._previous_page
        )
        self.previous_button.pack(side="right", padx=(8, 0))
        self.next_button = ctk.CTkButton(
            footer, text="Next", width=100, command=self._next_page
        )
        self.next_button.pack(side="right")
        self.status_label = ctk.CTkLabel(
            self.page_frame, text="", anchor="w", text_color="#f0ad4e"
        )
        self.status_label.grid(row=4, column=0, sticky="ew", pady=(8, 0))

    def show_settings(self) -> None:
        self._clear_page()
        ctk.CTkLabel(
            self.page_frame,
            text="API Key",
            font=ctk.CTkFont(size=28, weight="bold"),
        ).grid(row=0, column=0, sticky="w", pady=(0, 14))
        panel = ctk.CTkFrame(self.page_frame)
        panel.grid(row=1, column=0, sticky="new")
        panel.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            panel,
            text="Connect your HubcapDB API key",
            font=ctk.CTkFont(size=18, weight="bold"),
        ).grid(row=0, column=0, padx=20, pady=(20, 6), sticky="w")
        ctk.CTkLabel(
            panel,
            text=(
                "Get a key from hubcapmanifest.com. This app stores it in "
                "Windows Credential Manager."
            ),
            text_color="#8b949e",
            wraplength=680,
            justify="left",
        ).grid(row=1, column=0, padx=20, pady=(0, 16), sticky="w")
        self.key_entry = ctk.CTkEntry(
            panel,
            placeholder_text="Paste API key",
            show="•",
            height=40,
        )
        self.key_entry.grid(row=2, column=0, padx=20, pady=(0, 12), sticky="ew")
        if self.api_key:
            self.key_entry.insert(0, self.api_key)
        buttons = ctk.CTkFrame(panel, fg_color="transparent")
        buttons.grid(row=3, column=0, padx=20, pady=(0, 20), sticky="w")
        ctk.CTkButton(buttons, text="Save key", command=self._save_key).pack(
            side="left", padx=(0, 8)
        )
        ctk.CTkButton(
            buttons,
            text="Remove key",
            fg_color="#8b3030",
            hover_color="#a83c3c",
            command=self._remove_key,
        ).pack(side="left")
        self.settings_status = ctk.CTkLabel(
            self.page_frame, text="", anchor="w", text_color="#f0ad4e"
        )
        self.settings_status.grid(row=2, column=0, sticky="ew", pady=(10, 0))

    def _search(self) -> None:
        self.page = 0
        self._load_games()

    def _load_games(self) -> None:
        client = self.client
        if client is None:
            self.status_label.configure(text="Add your API key in API Key settings.")
            return
        app_type = self.type_menu.get()
        app_types = "" if app_type == "All types" else app_type
        search = self.search_entry.get().strip()
        sort_by = self.sort_menu.get()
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
        self.card_images.clear()
        self.count_label.configure(text=f"{self.total_games:,} games")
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
                text="No games match this search.",
                text_color="#8b949e",
            ).grid(row=0, column=0, padx=16, pady=24, sticky="w")
            return
        for index, game in enumerate(self.games):
            self._add_game_card(index, game)

    def _add_game_card(self, index: int, game: dict[str, Any]) -> None:
        card = ctk.CTkFrame(self.results, border_width=1, border_color="#30363d")
        card.grid(
            row=index // 3,
            column=index % 3,
            padx=7,
            pady=7,
            sticky="nsew",
        )
        card.grid_columnconfigure(0, weight=1)
        name = str(game.get("game_name") or "Unknown title")
        app_id = str(game.get("game_id") or "")
        image_label = ctk.CTkLabel(
            card,
            text="Loading thumbnail…",
            height=132,
            fg_color="#0d1117",
            text_color="#8b949e",
        )
        image_label.grid(row=0, column=0, padx=8, pady=(8, 0), sticky="ew")
        image_url = game.get("header_image")
        if isinstance(image_url, str) and image_url:
            self._load_thumbnail(app_id, image_url, image_label)
        else:
            image_label.configure(text="No thumbnail")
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
            text=f"App ID  {app_id}   ·   {game.get('app_type', 'game')}",
            text_color="#8b949e",
            anchor="w",
        ).grid(row=2, column=0, padx=14, pady=(0, 8), sticky="ew")
        ctk.CTkLabel(
            card,
            text=self._manifest_summary(game),
            text_color="#c9d1d9",
            anchor="w",
            wraplength=300,
        ).grid(row=3, column=0, padx=14, pady=(0, 10), sticky="ew")
        ctk.CTkButton(
            card,
            text="Details",
            height=30,
            command=lambda selected=game: self._open_details(selected),
        ).grid(row=4, column=0, padx=14, pady=(0, 14), sticky="ew")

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
        thumbnail = ctk.CTkImage(
            light_image=image,
            dark_image=image,
            size=(300, 140),
        )
        self.card_images[app_id] = thumbnail
        label.configure(image=thumbnail, text="")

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
        details = ctk.CTkTextbox(window, wrap="word")
        details.grid(row=2, column=0, padx=20, pady=8, sticky="nsew")
        details.insert("1.0", "Loading status and manifest contents…")
        details.configure(state="disabled")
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
            command=lambda: self._download(app_id, "lua"),
        ).pack(side="left")
        self._submit(
            lambda: (
                client.get_status(app_id),
                client.get_manifest_contents(app_id),
            ),
            lambda result: self._show_details(details, result),
            on_error=lambda error: self._set_text(details, str(error)),
        )

    def _close_details(self, app_id: str) -> None:
        window = self.detail_windows.pop(app_id, None)
        if window is not None and window.winfo_exists():
            window.destroy()

    def _show_details(
        self,
        textbox: ctk.CTkTextbox,
        result: tuple[dict[str, Any], dict[str, Any]],
    ) -> None:
        status, contents = result
        manifests = contents.get("manifests", [])
        lines = [
            f"Status: {status.get('status', 'unknown')}",
            f"Manifest exists: {status.get('manifest_file_exists', 'unknown')}",
            f"Update needed: {status.get('needs_update', 'unknown')}",
            f"File size: {self._format_size(status.get('file_size'))}",
            f"Last modified: {status.get('file_modified', 'unknown')}",
            f"Manifest count: {contents.get('manifest_count', len(manifests))}",
            "",
            "Manifest files",
        ]
        if isinstance(manifests, list) and manifests:
            for manifest in manifests:
                if isinstance(manifest, dict):
                    lines.append(
                        f"Depot {manifest.get('depot_id', '?')}  ·  "
                        f"Manifest {manifest.get('manifest_id', '?')}"
                    )
        else:
            lines.append("No manifest files listed.")
        self._set_text(textbox, "\n".join(lines))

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

    @staticmethod
    def _set_text(textbox: ctk.CTkTextbox, value: str) -> None:
        if not textbox.winfo_exists():
            return
        textbox.configure(state="normal")
        textbox.delete("1.0", "end")
        textbox.insert("1.0", value)
        textbox.configure(state="disabled")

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
        self.settings_status.configure(text="Saved API key removed.")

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
                self.after(0, lambda error=exc: callback(error))
            else:
                self.after(0, lambda value=result: on_success(value))

        future.add_done_callback(completed)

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
