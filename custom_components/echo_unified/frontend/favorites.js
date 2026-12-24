// Starred controls are persisted server-side per Home Assistant user (see
// favorites.py). This module only defines the seeded defaults and the star
// control itself; the panel holds the authoritative list from the snapshot.

const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, character => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[character]));

const labelFor = (name, starred) => `${starred ? 'Remove' : 'Add'} ${name} ${starred ? 'from' : 'to'} Favorites`;

// A small, quiet star. `type=button` keeps it out of any surrounding form and
// the label describes the action rather than only the current state.
export function starButton(entityId, name, starred = false) {
 const label = escapeHtml(labelFor(name, starred));
 return `<button type="button" class="star${starred ? ' active' : ''}" data-star="${escapeHtml(entityId)}" data-star-name="${escapeHtml(name)}" aria-pressed="${starred}" aria-label="${label}" title="${label}"><svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 3.6l2.6 5.4 5.9.8-4.3 4.2 1 5.9L12 17l-5.2 2.9 1-5.9-4.3-4.2 5.9-.8z"/></svg></button>`;
}

// Seed the first visit with common controls: volume, mute and
// the wake-word assignment selectors and thresholds. Anything missing from a
// runtime simply does not appear; starred defaults stay removable.
export function defaultFavoriteIds(device) {
 const ids = [];
 const add = id => { if (id && !ids.includes(id)) ids.push(id); };
 add(device?.controls?.volume?.entity_id);
 for (const entity of device?.entities || []) {
  const native = String(entity.object_id || '');
  const name = String(entity.name || '');
  const wakeSlot = entity.domain === 'select' && /^wake_word(_\d+)?$/.test(native);
  const wakeThreshold = entity.domain === 'number' && /^wake_word_threshold(_\d+)?$/.test(native);
  const mute = entity.domain === 'switch' && (native === 'mic_mute' || /^(microphone )?mute$/i.test(name));
  if (wakeSlot || wakeThreshold || mute) add(entity.entity_id);
 }
 return ids;
}

// An explicit server entry always wins, even when empty, so unstaring the
// seeded defaults does not bring them back on another browser.
export function favoriteIds(source, device) {
 const configured = source?.favorites?.[device?.id];
 return Array.isArray(configured) ? configured.slice() : defaultFavoriteIds(device);
}
