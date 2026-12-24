"""Per-user starred controls, persisted in Home Assistant storage.

The store holds one explicit list per user and device. A device with no entry
uses the frontend's seeded defaults; an empty list means the user removed them
all. No device state, credentials or other user data is written here.
"""

from __future__ import annotations

import asyncio
import copy
import re

from homeassistant.helpers.storage import Store

from .const import DOMAIN

STORAGE_KEY = f"{DOMAIN}.favorites"
STORAGE_VERSION = 1
MAX_DEVICES_PER_USER = 128
MAX_FAVORITES_PER_DEVICE = 256
MAX_ENTITY_ID_LENGTH = 255

_ENTITY_ID = re.compile(r"[a-z_]+\.[a-z0-9_]+")
_USER_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_DEVICE_ID = re.compile(r"[A-Za-z0-9_.:-]{1,64}")


def clean_entity_ids(values):
    """Return validated, ordered, deduplicated ids, or None for a non-list."""
    if not isinstance(values, list):
        return None
    cleaned = []
    for value in values:
        if (
            not isinstance(value, str)
            or len(value) > MAX_ENTITY_ID_LENGTH
            or not _ENTITY_ID.fullmatch(value)
            or value in cleaned
        ):
            continue
        cleaned.append(value)
        if len(cleaned) == MAX_FAVORITES_PER_DEVICE:
            break
    return cleaned


def _clean_users(stored):
    """Accept only the declared shape; drop anything else from disk."""
    users = {}
    raw = stored.get("users") if isinstance(stored, dict) else None
    if not isinstance(raw, dict):
        return users
    for user_id, devices in raw.items():
        if not isinstance(user_id, str) or not _USER_ID.fullmatch(user_id):
            continue
        if not isinstance(devices, dict):
            continue
        clean = {}
        for device_id, entity_ids in devices.items():
            if (
                len(clean) == MAX_DEVICES_PER_USER
                or not isinstance(device_id, str)
                or not _DEVICE_ID.fullmatch(device_id)
            ):
                continue
            ids = clean_entity_ids(entity_ids)
            if ids is not None:
                clean[device_id] = ids
        users[user_id] = clean
    return users


def _store(hass):
    data = hass.data.setdefault(DOMAIN, {})
    store = data.get("favorites_store")
    if store is None:
        store = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        data["favorites_store"] = store
    return store


async def async_load(hass):
    """Load and sanitize the store into hass.data."""
    users = _clean_users(await _store(hass).async_load())
    hass.data.setdefault(DOMAIN, {})["favorites"] = users
    return users


def favorites_for(hass, user_id):
    """Return this user's explicit device lists; never another user's."""
    users = hass.data.get(DOMAIN, {}).get("favorites")
    if not isinstance(users, dict):
        return {}
    return copy.deepcopy(users.get(user_id) or {})


async def async_set_favorites(hass, user_id, device_id, entity_ids):
    """Replace one device's list for one user and persist it."""
    if not isinstance(user_id, str) or not _USER_ID.fullmatch(user_id):
        raise ValueError("Unsupported user")
    if not isinstance(device_id, str) or not _DEVICE_ID.fullmatch(device_id):
        raise ValueError("Unsupported device")
    ids = clean_entity_ids(entity_ids)
    if ids is None:
        raise ValueError("Favorites must be a list of entity ids")
    # One storage record contains all users, so lock the entire transaction.
    lock = hass.data.setdefault(DOMAIN, {}).setdefault("favorites_lock", asyncio.Lock())
    async with lock:
        users = hass.data.get(DOMAIN, {}).get("favorites")
        if not isinstance(users, dict):
            users = await async_load(hass)
        user = dict(users.get(user_id) or {})
        if device_id not in user and len(user) >= MAX_DEVICES_PER_USER:
            raise ValueError("Too many devices with favorites")
        user[device_id] = ids
        updated = {**users, user_id: user}
        # Stars are infrequent; saving immediately keeps browsers consistent and
        # avoids a pending write if Home Assistant stops right after a change.
        await _store(hass).async_save({"users": updated})
        hass.data.setdefault(DOMAIN, {})["favorites"] = updated
        return ids
