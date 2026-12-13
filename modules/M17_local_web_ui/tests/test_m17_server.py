import socket

import pytest

from m17_web_ui.contracts import LOOPBACK_HOST, WebStartBuildPayload, WebUiSettings
from m17_web_ui.server import NoFreePortError, bind_listener


def test_busy_port_moves_to_the_next_one() -> None:
    first = bind_listener(0, 0)
    busy_port = int(first.getsockname()[1])
    try:
        second = bind_listener(busy_port, 20)
        try:
            assert second.getsockname()[0] == LOOPBACK_HOST
            assert second.getsockname()[1] != busy_port
        finally:
            second.close()
    finally:
        first.close()


def test_no_free_port_raises() -> None:
    holders: list[socket.socket] = [bind_listener(0, 0)]
    start = int(holders[0].getsockname()[1])
    try:
        for offset in range(1, 3):
            blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                blocker.bind((LOOPBACK_HOST, start + offset))
                blocker.listen(1)
                holders.append(blocker)
            except OSError:
                blocker.close()
        with pytest.raises(NoFreePortError):
            bind_listener(start, len(holders) - 1)
    finally:
        for holder in holders:
            holder.close()


def test_top_port_busy_raises_no_free_port_instead_of_overflowing() -> None:
    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        try:
            blocker.bind((LOOPBACK_HOST, 65535))
        except OSError:
            pytest.skip("port 65535 is not available")
        blocker.listen(1)
        with pytest.raises(NoFreePortError):
            bind_listener(65535, 3)
    finally:
        blocker.close()


def test_settings_defaults_match_the_spec() -> None:
    settings = WebUiSettings()
    assert (settings.port, settings.port_attempts, settings.auto_open_browser) == (8765, 10, True)


def test_start_payload_rejects_unknown_fields() -> None:
    with pytest.raises(ValueError, match="extra"):
        WebStartBuildPayload.model_validate({"prompt": "x", "unknown": 1})
