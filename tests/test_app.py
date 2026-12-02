from __future__ import annotations

from collections import OrderedDict
from typing import Any

from PIL import Image

from hubcapdb.app import GameCard, HubcapDesktopApp, ThumbnailState


def test_api_key_is_saved_only_after_successful_verification(
    monkeypatch: Any,
) -> None:
    saved_credentials: list[tuple[str, str, str]] = []
    callbacks: dict[str, Any] = {}

    class FakeClient:
        def __init__(self, api_key: str) -> None:
            self.api_key = api_key

        def get_user_stats(self) -> dict[str, str]:
            return {"status": "ok"}

    class FakePage:
        def __init__(self) -> None:
            self.busy_states: list[bool] = []

        def set_busy(self, busy: bool) -> None:
            self.busy_states.append(busy)

        def set_status(self, _message: str, _kind: str = "warning") -> None:
            pass

    app = HubcapDesktopApp.__new__(HubcapDesktopApp)
    app._key_verification_running = False
    app.api_key_page = FakePage()
    app.api_key = ""
    app.client = None

    def submit(
        task: Any,
        on_success: Any,
        *,
        on_error: Any = None,
    ) -> None:
        callbacks["task"] = task
        callbacks["on_success"] = on_success
        callbacks["on_error"] = on_error

    app._submit = submit
    app._set_connection_status = lambda _connected: None
    app.show_browse = lambda: None
    app._load_games = lambda: None

    monkeypatch.setattr("hubcapdb.app.HubcapApiClient", FakeClient)
    monkeypatch.setattr(
        "hubcapdb.app.keyring.set_password",
        lambda service, name, value: saved_credentials.append((service, name, value)),
    )

    HubcapDesktopApp._save_key(app, " test-key ")

    assert saved_credentials == []
    assert callbacks["task"]() == {"status": "ok"}
    callbacks["on_success"]({"status": "ok"})

    assert saved_credentials == [("HubcapDB-Desktop", "api_key", "test-key")]
    assert app._key_verification_running is False
    assert app.api_key == "test-key"
    assert app.api_key_page.busy_states == [True, False]


def test_load_games_skips_when_a_request_is_already_active() -> None:
    app = HubcapDesktopApp.__new__(HubcapDesktopApp)
    app._games_request_in_flight = True

    HubcapDesktopApp._load_games(app)


def test_game_loading_skeletons_appear_before_background_request() -> None:
    events: list[str] = []

    class FakeControl:
        def __init__(self, value: str = "") -> None:
            self.value = value

        def configure(self, **_kwargs: Any) -> None:
            pass

        def get(self) -> str:
            return self.value

    class FakeClient:
        def list_games(self, **_kwargs: Any) -> dict[str, Any]:
            return {"games": [], "total_count": 0}

    app = HubcapDesktopApp.__new__(HubcapDesktopApp)
    app._games_request_in_flight = False
    app.client = FakeClient()
    app.page = 0
    app.status_label = FakeControl()
    app.search_entry = FakeControl()
    app.type_menu = FakeControl("All app types")
    app.sort_menu = FakeControl("Recently updated")
    app.adult_switch = FakeControl()
    app._set_browse_controls_enabled = lambda _enabled: None
    app._update_pagination_controls = lambda: None
    app._show_loading_skeletons = lambda: events.append("skeletons")
    app._submit = lambda *_args, **_kwargs: events.append("request")

    HubcapDesktopApp._load_games(app)

    assert events == ["skeletons", "request"]
    assert app._games_request_in_flight is True


def test_thumbnail_requests_are_deduplicated_and_cached(
    monkeypatch: Any,
) -> None:
    app = HubcapDesktopApp.__new__(HubcapDesktopApp)
    app._thumbnail_cache = OrderedDict()
    app._thumbnail_waiters = {}
    app._card_generation = 1
    jobs: list[tuple[Any, Any]] = []
    displayed: list[tuple[GameCard, Image.Image]] = []

    def submit(task: Any, on_success: Any, *, on_error: Any = None) -> None:
        jobs.append((task, on_success))

    class FakeLabel:
        def configure(self, **_kwargs: Any) -> None:
            pass

        def winfo_exists(self) -> bool:
            return True

    app._submit = submit
    app._display_thumbnail = lambda card, image: displayed.append((card, image))
    monkeypatch.setattr(
        "hubcapdb.app.fetch_thumbnail",
        lambda _url: Image.new("RGB", (400, 300), color="purple"),
    )
    cards = [
        GameCard(
            frame=object(),
            thumbnail_label=FakeLabel(),
            title_label=object(),
            metadata_labels=(),
            game_id="440",
            thumbnail_url="https://cdn.cloudflare.steamstatic.com/steam/apps/440/header.jpg",
            generation=1,
        )
        for _ in range(3)
    ]

    HubcapDesktopApp._load_thumbnail(app, cards[0])
    HubcapDesktopApp._load_thumbnail(app, cards[1])
    assert len(jobs) == 1
    image = jobs[0][0]()
    jobs[0][1](image)
    HubcapDesktopApp._load_thumbnail(app, cards[2])

    assert len(displayed) == 3
    assert [card for card, _image in displayed] == cards
    assert displayed[0][1].size == (640, 320)
    assert len(jobs) == 1
    assert all(card.thumbnail_state is ThumbnailState.LOADED for card in cards)


def test_stale_thumbnail_result_does_not_update_new_card_generation() -> None:
    app = HubcapDesktopApp.__new__(HubcapDesktopApp)
    app._card_generation = 2
    app._thumbnail_cache = OrderedDict()
    app._thumbnail_waiters = {}
    displayed: list[GameCard] = []
    app._display_thumbnail = lambda card, _image: displayed.append(card)
    card = GameCard(
        frame=object(),
        thumbnail_label=object(),
        title_label=object(),
        metadata_labels=(),
        game_id="440",
        thumbnail_url="https://cdn.cloudflare.steamstatic.com/steam/apps/440/header.jpg",
        generation=1,
        thumbnail_state=ThumbnailState.LOADING,
    )
    app._thumbnail_waiters[card.thumbnail_url] = [card]

    HubcapDesktopApp._thumbnail_loaded(
        app,
        card.thumbnail_url,
        Image.new("RGB", (640, 320), color="purple"),
    )

    assert displayed == []
    assert card.thumbnail_state is ThumbnailState.LOADING
    assert card.image is None


def test_thumbnail_failure_sets_permanent_fallback_state() -> None:
    app = HubcapDesktopApp.__new__(HubcapDesktopApp)
    app._card_generation = 1
    app._thumbnail_waiters = {}
    app._icon = lambda _name, _size: None
    updates: list[dict[str, Any]] = []

    class FakeLabel:
        def configure(self, **kwargs: Any) -> None:
            updates.append(kwargs)

        def winfo_exists(self) -> bool:
            return True

    card = GameCard(
        frame=object(),
        thumbnail_label=FakeLabel(),
        title_label=object(),
        metadata_labels=(),
        game_id="440",
        thumbnail_url="https://cdn.cloudflare.steamstatic.com/steam/apps/440/header.jpg",
        generation=1,
        thumbnail_state=ThumbnailState.LOADING,
    )
    app._thumbnail_waiters[card.thumbnail_url] = [card]

    HubcapDesktopApp._thumbnail_failed(
        app,
        card.thumbnail_url,
        RuntimeError("image unavailable"),
    )

    assert card.thumbnail_state is ThumbnailState.FAILED
    assert updates[-1] == {"image": None, "text": "Thumbnail unavailable"}
