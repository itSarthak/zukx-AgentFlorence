"""Tests never reach a paid or external API: sockets are blocked unless a test asks for loopback."""

import pytest

LOOPBACK_MARKERS = ("integration", "e2e", "isolation")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if any(item.get_closest_marker(name) for name in LOOPBACK_MARKERS):
            item.add_marker(pytest.mark.allow_hosts(["127.0.0.1"]))
