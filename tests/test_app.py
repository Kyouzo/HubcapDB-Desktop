from __future__ import annotations

from typing import Any

from hubcapdb.app import HubcapDesktopApp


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
