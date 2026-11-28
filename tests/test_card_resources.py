"""Tests for Lovelace card resource registration (cache-busting URLs)."""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from custom_components.scada_alarm_manager import (
    BANNER_URL,
    OVERVIEW_URL,
    _async_register_card_resources,
    _async_remove_card_resources,
    _get_lovelace_resources,
)


class FakeStorageResources:
    """Minimal stand-in for Lovelace's ResourceStorageCollection."""

    def __init__(self, urls: list[str]) -> None:
        self.loaded = True
        self._items = {str(i): {"id": str(i), "url": u, "type": "module"} for i, u in enumerate(urls)}
        self._next = len(urls)

    def async_items(self) -> list[dict[str, Any]]:
        return list(self._items.values())

    async def async_load(self) -> None:
        self.loaded = True

    async def async_create_item(self, data: dict[str, Any]) -> None:
        self._items[str(self._next)] = {"id": str(self._next), **data}
        self._next += 1

    async def async_delete_item(self, item_id: str) -> None:
        del self._items[item_id]

    def urls(self) -> set[str]:
        return {item["url"] for item in self._items.values()}


class FakeYamlResources:
    """Read-only YAML-mode collection: no async_create_item."""

    def async_items(self) -> list[dict[str, Any]]:
        return []


@dataclass
class FakeLovelaceData:
    """Mirrors HA's LovelaceData dataclass (attribute access, not a container)."""

    resource_mode: str
    resources: Any


def _hass(lovelace: Any) -> Any:
    return SimpleNamespace(data={"lovelace": lovelace})


def _patch_version(version: str):
    return patch(
        "custom_components.scada_alarm_manager.async_get_integration",
        AsyncMock(return_value=SimpleNamespace(version=version)),
    )


class TestGetLovelaceResources:
    """_get_lovelace_resources handles every shape of hass.data['lovelace']."""

    def test_dataclass_storage_mode(self):
        res = FakeStorageResources([])
        assert _get_lovelace_resources(_hass(FakeLovelaceData("storage", res))) is res

    def test_legacy_dict(self):
        res = FakeStorageResources([])
        assert _get_lovelace_resources(_hass({"resources": res})) is res

    def test_yaml_mode_is_unavailable(self):
        assert _get_lovelace_resources(_hass(FakeLovelaceData("yaml", FakeYamlResources()))) is None

    def test_missing(self):
        assert _get_lovelace_resources(SimpleNamespace(data={})) is None
        assert _get_lovelace_resources(_hass({})) is None


class TestRegisterCardResources:
    """Stale ?v= URLs are replaced with the current integration version."""

    @pytest.mark.parametrize("wrap", [lambda r: FakeLovelaceData("storage", r), lambda r: {"resources": r}])
    async def test_replaces_stale_version(self, wrap):
        res = FakeStorageResources([f"{OVERVIEW_URL}?v=0.7.1", f"{BANNER_URL}?v=0.7.1", "/local/other.js?v=1"])
        with _patch_version("0.29.1"):
            await _async_register_card_resources(_hass(wrap(res)))
        assert res.urls() == {f"{OVERVIEW_URL}?v=0.29.1", f"{BANNER_URL}?v=0.29.1", "/local/other.js?v=1"}

    async def test_idempotent(self):
        res = FakeStorageResources([f"{OVERVIEW_URL}?v=0.29.1", f"{BANNER_URL}?v=0.29.1"])
        with _patch_version("0.29.1"):
            await _async_register_card_resources(_hass(FakeLovelaceData("storage", res)))
        assert len(res.async_items()) == 2

    async def test_yaml_mode_does_not_raise(self):
        with _patch_version("0.29.1"):
            await _async_register_card_resources(_hass(FakeLovelaceData("yaml", FakeYamlResources())))

    async def test_remove(self):
        res = FakeStorageResources([f"{OVERVIEW_URL}?v=0.29.1", f"{BANNER_URL}?v=0.29.1", "/local/other.js"])
        await _async_remove_card_resources(_hass(FakeLovelaceData("storage", res)))
        assert res.urls() == {"/local/other.js"}
