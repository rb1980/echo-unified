import assert from 'node:assert/strict';

globalThis.HTMLElement = class {
  attachShadow() { this.shadowRoot = {querySelectorAll: () => []}; }
  get isConnected() { return true; }
};
const registry = new Map();
globalThis.customElements = {
  get: name => registry.get(name),
  define: (name, value) => registry.set(name, value),
};

const {EchoUnifiedPanel} = await import('../custom_components/echo_unified/frontend/panel.js');
const panel = new EchoUnifiedPanel();
let renders = 0;
panel.render = () => { renders += 1; };

panel.beginInteraction();
assert.equal(panel.renderWhenIdle(), false, 'an open control must defer fleet updates');
assert.equal(renders, 0, 'an incoming snapshot must not replace the focused control');
assert.equal(panel.renderDeferred, true);

panel.endInteraction();
assert.equal(renders, 1, 'the newest snapshot renders after an unchanged control closes');
assert.equal(panel.renderDeferred, false);

panel.beginInteraction();
panel.editing = true;
panel.renderWhenIdle();
panel.endInteraction();
assert.equal(renders, 1, 'an unsaved selection must survive blur and later snapshots');

panel.editing = false;
panel.interacting = false;
assert.equal(panel.renderWhenIdle(), true);
assert.equal(renders, 2);

console.log('frontend interaction render gate: ok');

// Favorites: the device opens on the starred controls, and every control
// carries a star. Defaults are computed from stable entity semantics.
const {favoriteIds} = await import('../custom_components/echo_unified/frontend/favorites.js');
const fixture = {
  id: 'dot-1', name: 'Dot One', runtime: 'techo5', version: '1.0.42',
  controls: {volume: {entity_id: 'media_player.dot_1', available: true, writable: true, step_writable: true, value: 0.4}},
  audio_page: 'audio',
  pages: [{id: 'audio', title: 'Audio'}, {id: 'group:mic', title: 'Microphone'}],
  entities: [
    {entity_id: 'switch.mic_mute', name: 'Microphone mute', domain: 'switch', component: 'Microphone', object_id: 'mic_mute', available: true, hidden: false, disabled: false, metadata: {}, ui: {page: 'group:mic', widget: 'toggle', writable: true, value: false}},
    {entity_id: 'button.wake_1', name: 'Wake', domain: 'button', component: 'Assistant 1', object_id: 'wake_assistant_1', available: true, hidden: false, disabled: false, metadata: {}, ui: {page: 'assistant:1', widget: 'action', writable: true}},
    {entity_id: 'button.wake_2', name: 'Wake', domain: 'button', component: 'Assistant 2', object_id: 'wake_assistant_2', available: true, hidden: false, disabled: false, metadata: {}, ui: {page: 'assistant:2', widget: 'action', writable: true}},
    {entity_id: 'select.wake_word', name: 'Wake word', domain: 'select', component: 'Device', object_id: 'wake_word', available: true, hidden: false, disabled: false, metadata: {}, ui: {page: 'group:mic', widget: 'select', writable: true, options: ['okay_nabu', 'hey_jarvis'], value: 'okay_nabu'}},
    {entity_id: 'number.wake_threshold', name: 'Wake word threshold', domain: 'number', component: 'Device', object_id: 'wake_word_threshold', available: true, hidden: false, disabled: false, metadata: {}, ui: {page: 'group:mic', widget: 'number', writable: true, min: 0.5, max: 0.99, step: 0.01, value: 0.6}},
    {entity_id: 'sensor.ambient_noise', name: 'Ambient noise', domain: 'sensor', component: 'Microphone', object_id: 'ambient_noise', available: true, hidden: false, disabled: false, metadata: {unit_of_measurement: 'dBFS'}, ui: {page: 'group:mic', widget: 'reading', writable: false, value: -40}},
  ],
};
panel.data = {devices: [fixture]};
panel.selected = fixture.id;
let html = panel.details(fixture);
assert.equal(panel.activePage, 'favorites', 'a device opens on Favorites');
assert.ok(html.indexOf('data-page="favorites"') < html.indexOf('data-page="audio"'), 'Favorites is the first tab');
assert.match(html, /class="toolbar active" data-page="favorites"/);
assert.match(html, /data-audio="volume"/, 'starred volume renders as a speaker control');
assert.match(html, /data-star="media_player\.dot_1"/);
assert.match(html, /data-star="switch\.mic_mute"/);
assert.match(html, /data-star="select\.wake_word"/);
assert.match(html, /data-star="number\.wake_threshold"/);
assert.doesNotMatch(html, /Ambient noise/, 'an unstarred reading stays off Favorites');
assert.equal((html.match(/data-star="/g) || []).length, 4, 'one star per starred control');
assert.match(html, /<div class="setting-name"><button type="button" class="star active" data-star="switch\.mic_mute"/, 'the star leads the setting row');
assert.ok(html.indexOf('data-star="media_player.dot_1"') < html.indexOf('class="audio-control"'), 'the star leads the speaker row');
assert.doesNotMatch(html, /id="entity-search"/, 'Favorites has no search bar');

// Unstarring from Favorites removes only that control and sends the full
// resulting list, so the server can store it against this user.
const calls = [];
panel._hass = {callWS: async message => { calls.push(message); return {saved: true, entity_ids: message.entity_ids}; }};
await panel.toggleFavorite('switch.mic_mute');
assert.deepEqual(calls.at(-1), {
  type: 'echo_unified/set_favorites',
  device_id: 'dot-1',
  entity_ids: ['media_player.dot_1', 'select.wake_word', 'number.wake_threshold'],
});
assert.deepEqual(favoriteIds(panel.data, fixture), calls.at(-1).entity_ids);
html = panel.details(fixture);
assert.doesNotMatch(html, /data-star="switch\.mic_mute"/);
assert.match(html, /data-star="select\.wake_word"/);
assert.equal((html.match(/data-star="/g) || []).length, 3);

// A snapshot carrying this user's stored list is authoritative, including an
// explicit empty selection that hides the seeded defaults.
panel.data = {devices: [fixture], favorites: {'dot-1': ['select.wake_word']}};
html = panel.details(fixture);
assert.equal((html.match(/data-star="/g) || []).length, 1);
assert.doesNotMatch(html, /data-audio="volume"/, 'an unstarred volume leaves the Favorites audio row out');
panel.data = {devices: [fixture], favorites: {'dot-1': []}};
html = panel.details(fixture);
assert.match(html, /Star a control on any page/, 'an empty stored selection shows the hint');
assert.equal((html.match(/data-star="/g) || []).length, 0);

// A failed save restores the previous stars and reports the error.
panel.data = {devices: [fixture]};
panel.messages.clear();
panel._hass = {callWS: async () => { throw new Error('offline'); }};
await panel.toggleFavorite('sensor.ambient_noise');
assert.ok(!favoriteIds(panel.data, fixture).includes('sensor.ambient_noise'));
assert.equal(panel.messages.get('dot-1'), 'offline');

// Stars are present on every ordinary page too, not just Favorites.
panel.activePage = 'group:mic';
html = panel.details(fixture);
assert.match(html, /data-star="sensor\.ambient_noise"/, 'readings can be starred');
assert.match(html, /data-star="switch\.mic_mute"/);
assert.match(html, /data-page="favorites"/, 'Favorites remains reachable from another page');
assert.match(html, /id="entity-search"/, 'other pages keep the control search');
panel.search='ambient';
html = panel.details(fixture);
assert.match(html, /data-star="sensor\.ambient_noise"/, 'search filters the current page');
assert.doesNotMatch(html, /data-star="switch\.mic_mute"/);
panel.search='';
panel.activePage='favorites';
html = panel.details(fixture);
assert.doesNotMatch(html, /id="entity-search"/, 'search stays off when returning to Favorites');

// Moving to a different device keeps Favorites as its opening page.
panel.selected = 'dot-2';
panel.activePage = null; // selecting a device clears the tab, as the card handler does
panel.details({...fixture, id: 'dot-2'});
assert.equal(panel.activePage, 'favorites');

console.log('favorites tab rendering: ok');

// Collapsible sections keep the operator's choice across the periodic refresh,
// which replaces the whole shadow tree (the same failure mode as the dropdowns).
delete panel.render;
panel.selected = 'dot-1';
panel.activePage = 'group:mic';
panel.expanded.clear();
html = panel.details(fixture);
assert.match(html, /id="readings" data-expand="readings"\s*>/, 'readings start collapsed away from Favorites');
panel.expanded.set(panel.expandKey('readings'), true);
html = panel.details(fixture);
assert.match(html, /id="readings" data-expand="readings"\s+open>/, 'an opened section renders open again');
panel.activePage = 'administration';
html = panel.details(fixture);
assert.match(html, /<details data-expand="inventory">/, 'the diagnostics section is tracked too');
const adminFixture = {...fixture, native_admin: {implementation: 'TECHO5', url: 'http://dot1.local', url_source: 'runtime_default', reported_software: '1.0.42', hint: 'Fixture hint'}};
html = panel.details(adminFixture);
assert.match(html, /<details data-expand="admin-address">/, 'the admin address section is tracked too');

// A stored choice is re-applied to the elements the next render creates.
const collapses = [{dataset: {expand: 'readings'}, open: true, listeners: {}, addEventListener(type, listener) { this.listeners[type] = listener; }}];
panel.shadowRoot = {innerHTML: '', querySelector: () => ({onclick: null, oninput: null, onsubmit: null, addEventListener() {}}), querySelectorAll: selector => selector === 'details[data-expand]' ? collapses : []};
panel.activePage = 'favorites';
panel.expanded.clear();
panel.render();
assert.equal(collapses[0].open, true, 'the first render applies the section default');
collapses[0].open = false;
collapses[0].listeners.toggle();
assert.equal(panel.expandedOpen('readings', true), false, 'closing the section is remembered');

const nextCollapses = [{dataset: {expand: 'readings'}, open: true, listeners: {}, addEventListener(type, listener) { this.listeners[type] = listener; }}];
panel.shadowRoot.querySelectorAll = selector => selector === 'details[data-expand]' ? nextCollapses : [];
panel.render();
assert.equal(nextCollapses[0].open, false, 'an incoming snapshot no longer re-opens the section');

panel.selected = 'dot-2';
assert.equal(panel.expandedOpen('readings', false), false, 'another device does not inherit the open section');

console.log('collapsible section state: ok');

// The fleet card keeps hardware controls outside the Manage device button and
// only enables capabilities with a unique, writable registry mapping.
const {fleetControls} = await import('../custom_components/echo_unified/frontend/fleet.js');
const {art} = await import('../custom_components/echo_unified/frontend/art.js');
let fleet = fleetControls(fixture);
assert.equal(fleet.mute.entity_id, 'switch.mic_mute');
assert.equal(fleet.volume.entity_id, 'media_player.dot_1');
assert.deepEqual(fleet.actions.map(row => row.entity_id), ['button.wake_1', 'button.wake_2']);
let card = panel.fleetCard(fixture, 0);
assert.match(card, /^<article class="card/);
assert.match(card, /data-fleet-control="mute" data-lit="false"/);
assert.match(card, /data-fleet-control="volume-up"/);
assert.match(card, /data-fleet-control="action"/);
assert.match(card, /<button class="manage-card" data-device="dot-1">/);
assert.ok(card.indexOf('data-fleet-control="action"') < card.indexOf('<button class="manage-card"'), 'artwork controls are not nested in the navigation button');

const mutedFixture = structuredClone(fixture);
mutedFixture.entities.find(row => row.object_id === 'mic_mute').ui.value = true;
card = panel.fleetCard(mutedFixture, 0);
assert.match(card, /data-fleet-control="mute" data-lit="true"/);
assert.match(card, /class="mute-slash"/);

const noStep = structuredClone(fixture);
noStep.controls.volume.step_writable = false;
fleet = fleetControls(noStep);
assert.equal(fleet.volume, null);
assert.match(art('fixture', {volume: fleet.volume}), /data-fleet-control="volume-up"[^>]+aria-disabled="true"/);

// A volume click uses the device's native step endpoint and updates the local
// card immediately from authoritative readback.
const fleetCalls = [];
panel.data = {devices: [fixture]};
panel.pending.clear();
panel.messages.clear();
panel.render = () => {};
panel._hass = {callWS: async message => {fleetCalls.push(message);return {confirmed: true, value: 0.4333333};}};
await panel.stepVolume('dot-1', 1);
assert.deepEqual(fleetCalls.at(-1), {type: 'echo_unified/step_volume', device_id: 'dot-1', direction: 1});
assert.equal(fixture.controls.volume.value, 0.4333333);

console.log('fleet artwork controls: ok');

// Only Companion registrations with a verified model pair get Show cards.
const shows = new EchoUnifiedPanel();
shows.render = () => {};
const crown = {id:'one',manufacturer:'Amzn',model:'Echo Show 8',name:'Echo Show 8',identifiers:[['mobile_app','a']]};
const athena = {...crown,id:'two',manufacturer:'Amazon',model:'Echo Show 8 (2nd Generation)',name_by_user:'Kitchen & <Hall>'};
shows._hass = {callWS: async ({type}) => {
  assert.equal(type,'config/device_registry/list');
  return [athena,crown,{...crown,id:'clone',identifiers:[['music_assistant','a']]},
    {...crown,id:'off',disabled_by:'user'},{...crown,id:'tablet',model:'SM-T530NU'}];
}};
await shows.loadShows(0);
const showHtml = shows.fleetMarkup([fixture]);
assert.equal((showHtml.match(/data-show-generation=/g)||[]).length,2);
assert.match(showHtml,/Kitchen &amp; &lt;Hall&gt;/);
assert.match(showHtml,/device\/one"/);
assert.match(showHtml,/device\/two"/);
assert.doesNotMatch(shows.fleetMarkup([]),/data-fleet-control/);
assert.equal((shows.fleetMarkup([{...fixture,id:'one'}]).match(/data-show-generation=/g)||[]).length,1);
shows._hass.callWS = async () => {throw Error('offline');};
await shows.loadShows(-1);
assert.ok(!shows.showError);
await shows.loadShows(0);
assert.equal(shows.showError,true);
console.log('Echo Show Companion cards: ok');
shows._hass.callWS = async ({type}) => type==='config/device_registry/list'
  ? [crown, {...athena,identifiers:[],config_entries:['app']},
     {...athena,id:'audio',identifiers:[],config_entries:['music']}]
  : [{entry_id:'app',domain:'mobile_app'},{entry_id:'music',domain:'music_assistant'}];
await shows.loadShows(0);
assert.deepEqual(shows.shows.map(s=>s.id),['one','two']);

const {showControls, showRow, sendShowCommand} = await import('../custom_components/echo_unified/frontend/shows.js');
const first = {player:'media_player.first',notify:'notify.first'};
const second = {player:'media_player.second',wake:'button.second'};
const attrs = {volume_level:.5,is_volume_muted:false,supported_features:1032};
const showCalls = [];
const ha = {
  services:{notify:{mobile_app_first:{}}},
  states:{
    [first.player]:{state:'playing',attributes:{...attrs}},
    [second.player]:{state:'idle',attributes:{...attrs}},
    [first.notify]:{state:'unknown'}, [second.wake]:{state:'unknown'}
  },
  async callWS(msg) {
    showCalls.push(msg);
    return msg.action==='action'?{requested:true}:msg.action==='mute'?{muted:true}:{level:.6};
  }
};
assert.equal(showRow(showControls(ha,first),false).match(/<button/g).length,4);
for (const [id,target] of [['one',first],['two',second]]) {
  for(const action of ['up','down','mute','mute','action']){
    await sendShowCommand(ha,id,target,action);
    assert.deepEqual(showCalls.at(-1),{type:'echo_unified/show_command',device_id:id,action,
      expected_entity:action==='action'?(target.wake||target.notify):target.player});
  }
}
ha.states[second.wake].state='unavailable';
ha.states[first.player].attributes.group_members=[first.player,second.player];
ha.states[second.player].attributes.volume_level=1;
for(const [target,action] of [[first,'mute'],[second,'up'],[second,'action'],[{},'down']]){
  await assert.rejects(sendShowCommand(ha,'one',target,action),/unavailable/);
}
assert.equal(showCalls.length,10);
shows.data={show_links:{one:{notify:'notify.echo_show_1'}}};
ha.states['notify.echo_show_1']={state:'unknown'};
ha.services.notify.mobile_app_echo_show_8={};
ha.services.notify.mobile_app_echo_show_1={};
await sendShowCommand(ha,'one',shows.showLinks('one'),'action');
assert.deepEqual(showCalls.at(-1),{type:'echo_unified/show_command',device_id:'one',action:'action',expected_entity:'notify.echo_show_1'});
console.log('Show audio and assistant routing: ok');

shows._hass={areas:{office:{name:'Office & Bar'}},devices:{one:{area_id:'office'}}};
assert.match(shows.showCard(shows.shows[0]),/Room · <\/span>Office &amp; Bar/);
assert.match(shows.fleetCard({...fixture,area_id:'office'},0),/Room · <\/span>Office &amp; Bar/);
assert.match(shows.showCard(shows.shows[1]),/Room · <\/span>Unassigned/);
shows._hass.devices.one.area_id=null;
assert.match(shows.roomLine({id:'one',area_id:'office'}),/Unassigned/);
console.log('Fleet area labels: ok');

const {nativeAdmin}=await import('../custom_components/echo_unified/frontend/admin.js');
const {entityCards}=await import('../custom_components/echo_unified/frontend/entities.js');
const {audioPanel}=await import('../custom_components/echo_unified/frontend/audio.js');
globalThis.location={origin:'https://ha.example'};
const adminLink=url=>nativeAdmin({native_admin:{url}});
assert.match(adminLink('http://device.example'),/unencrypted HTTP/);
assert.match(adminLink('https://device.example'),/outside Home Assistant/);
assert.match(adminLink('https://device.example'),/shared with all administrators/);
assert.doesNotMatch(adminLink('https://ha.example/path'),/outside Home Assistant/);
assert.doesNotMatch(adminLink('/hassio/ingress/demo'),/outside Home Assistant/);
assert.match(adminLink('/hassio/ingress/demo'),/href="\/hassio\/ingress\/demo"/);
for (const value of ['javascript:invalid','https://host.example/\u202e','//other.example','https://user@host.example']){
  assert.doesNotMatch(adminLink(value),/href=/);
}
const unusual='"<fixture>&';
for(const markup of [
  art(unusual),audioPanel({controls:{}},false,null,{empty:unusual}),
  audioPanel({controls:{gain:{value:unusual},[unusual]:{value:2}}}),
  entityCards([{entity_id:unusual,name:unusual,metadata:{},ui:{widget:'number',min:unusual,max:unusual,step:unusual,value:unusual}}])
]){
  assert.ok(!markup.includes('<fixture>'));
  assert.match(markup,/&quot;&lt;fixture&gt;&amp;/);
}
console.log('Admin destination warnings and markup escaping: ok');
