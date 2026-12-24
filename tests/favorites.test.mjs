import assert from 'node:assert/strict';

const {defaultFavoriteIds, favoriteIds, starButton} = await import('../custom_components/echo_unified/frontend/favorites.js');

const entity = (entity_id, domain, object_id, name) => ({
  entity_id,
  domain,
  object_id,
  name,
  available: true,
  hidden: false,
  disabled: false,
  metadata: {},
});

const device = {
  id: 'dot-1',
  controls: {volume: {entity_id: 'media_player.dot_1'}},
  entities: [
    entity('media_player.dot_1', 'media_player', 'speaker', 'Speaker'),
    entity('switch.mic_mute', 'switch', 'mic_mute', 'Microphone mute'),
    entity('switch.wake_word_calls', 'switch', 'wake_word_during_calls', 'Wake word during calls'),
    entity('select.wake_word', 'select', 'wake_word', 'Wake word'),
    entity('select.wake_word_2', 'select', 'wake_word_2', 'Wake word 2'),
    entity('select.wake_word_tone', 'select', 'wake_word_tone', 'Wake word tone'),
    entity('number.wake_threshold', 'number', 'wake_word_threshold', 'Wake word threshold'),
    entity('number.wake_threshold_2', 'number', 'wake_word_threshold_2', 'Wake word threshold'),
    entity('select.mute_led', 'select', 'mute_led_brightness', 'Mute LED brightness'),
  ],
};

// Volume, mute, wake-word assignment slots and thresholds are seeded; lookalike
// controls (wake tones, mute-LED settings, wake during calls) are not.
assert.deepEqual(defaultFavoriteIds(device), [
  'media_player.dot_1',
  'switch.mic_mute',
  'select.wake_word',
  'select.wake_word_2',
  'number.wake_threshold',
  'number.wake_threshold_2',
]);
assert.deepEqual(defaultFavoriteIds({id: 'x', entities: []}), []);

// The snapshot's server-side, per-user list wins over the seeded defaults.
assert.deepEqual(favoriteIds({devices: [device]}, device), defaultFavoriteIds(device));
assert.deepEqual(favoriteIds({favorites: {}}, device), defaultFavoriteIds(device));
assert.deepEqual(
  favoriteIds({favorites: {'dot-1': ['select.wake_word', 'switch.mic_mute']}}, device),
  ['select.wake_word', 'switch.mic_mute'],
);
// An explicit empty list is preserved, so unstarred defaults stay gone.
assert.deepEqual(favoriteIds({favorites: {'dot-1': []}}, device), []);
// Other users' entries (never sent) or other devices do not leak in.
assert.deepEqual(favoriteIds({favorites: {'dot-2': ['switch.mic_mute']}}, device), defaultFavoriteIds(device));

// The star is a quiet, labelled toggle and escapes user-visible names.
const active = starButton('switch.mic_mute', 'Mic "mute"', true);
assert.match(active, /class="star active"/);
assert.match(active, /aria-pressed="true"/);
assert.match(active, /aria-label="Remove Mic &quot;mute&quot; from Favorites"/);
assert.match(active, /data-star="switch\.mic_mute"/);
const inactive = starButton('select.wake_word', 'Wake word', false);
assert.match(inactive, /class="star"/);
assert.doesNotMatch(inactive, /active/);
assert.match(inactive, /aria-pressed="false"/);
assert.match(inactive, /Add Wake word to Favorites/);

console.log('favorites seeding and star markup: ok');
