"""Exercise the queued script on an isolated Home Assistant with a silent player."""

import asyncio
from pathlib import Path

import pytest

pytest.importorskip("homeassistant")
import yaml
from homeassistant import setup
from homeassistant.config_entries import ConfigEntries
from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    area_registry,
    category_registry,
    device_registry,
    entity_registry,
    floor_registry,
    issue_registry,
    label_registry,
    restore_state,
)
from homeassistant.loader import async_setup as loader_setup


@pytest.mark.asyncio
async def test_announcement(tmp_path):
    config = yaml.safe_load(
        (Path(__file__).parents[1] / "announcement.yaml").read_text()
    )
    chime = config["variables"]["chime"]
    hass = HomeAssistant(str(tmp_path))
    loader_setup(hass)
    hass.config_entries = ConfigEntries(hass, {})
    await hass.config_entries.async_initialize()
    device_registry.async_setup(hass)
    registries = (
        area_registry,
        category_registry,
        device_registry,
        entity_registry,
        floor_registry,
        issue_registry,
        label_registry,
        restore_state,
    )
    await asyncio.gather(
        *(registry.async_load(hass, load_empty=True) for registry in registries)
    )
    await hass.async_start()
    calls = []
    started = asyncio.Event()
    release = asyncio.Event()

    async def record(call):
        calls.append(
            (
                call.data["url"],
                call.data["use_pre_announce"],
                call.data["pre_announce_url"],
            )
        )
        if call.data["url"] == chime:
            started.set()
            await release.wait()

    hass.services.async_register("music_assistant", "play_announcement", record)

    async def announce(url):
        await hass.services.async_call(
            "script", "demo_voice", {"url": url}, blocking=True
        )

    try:
        assert await setup.async_setup_component(
            hass, "script", {"script": {"demo_voice": config}}
        )
        await hass.async_block_till_done()
        await announce("direct")
        assert calls == [("direct", False, chime)]
        calls.clear()
        async with asyncio.timeout(5):
            cue = asyncio.create_task(announce(chime))
            while hass.states.get("script.demo_voice").state != "on":
                await asyncio.sleep(0)
            await announce("fast")
            await cue
        assert calls == [("fast", True, chime)]
        calls.clear()
        async with asyncio.timeout(5):
            cue = asyncio.create_task(announce(chime))
            await started.wait()
            reply = asyncio.create_task(announce("slow"))
            release.set()
            await asyncio.gather(cue, reply)
        assert calls == [(chime, False, chime), ("slow", False, chime)]
    finally:
        release.set()
        await hass.async_stop()
