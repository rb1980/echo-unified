// The artwork buttons operate only the explicitly linked Sendspin player.
// Android microphone privacy and media mute are independent.
export function showControls(hass, links = {}) {
  const states = hass?.states || {};
  const player = states[links.player];
  const attrs = player?.attributes || {};
  const active = s => s && s.state !== 'unavailable';
  const grouped = attrs.group_members?.some(id => id !== links.player);
  const ready = active(player) && !['unknown','off'].includes(player.state) && !grouped;
  const level = attrs.volume_level;
  const muted = attrs.is_volume_muted;
  const step = ready && (attrs.supported_features & 1024) && Number.isFinite(level);
  const canMute = ready && (attrs.supported_features & 8) && typeof muted === 'boolean';
  const wake = links.wake || links.notify;
  return {
    level: ready && Number.isFinite(level) ? level : null,
    muted: ready && muted === true,
    grouped,
    calls: {
      mute: canMute && links.player,
      down: step && level > 0 && links.player,
      up: step && level < 1 && links.player,
      action: active(states[wake]) && wake
    }
  };
}

export function showRow(controls, pending) {
  const {muted, calls, grouped} = controls;
  const icons = [
    ['mute',muted?'Unmute Sendspin':'Mute Sendspin',
      '<path d="M3 9h4l5-4v14l-5-4H3z"/>'+(muted?'<path d="m16 10 5 5m0-5-5 5"/>':'<path d="M16 9q3 3 0 6m3-9q6 6 0 12"/>')],
    ['down','Volume down','<path d="M5 12h14"/>'],
    ['up','Volume up','<path d="M5 12h14M12 5v14"/>'],
    ['action','Wake assistant','<circle cx="12" cy="12" r="5" fill="currentColor"/>']
  ];
  return '<div class="show-row" role="group" aria-label="Show controls">'+icons.map(([id,label,icon])=>{
    const reason = calls[id]?'':id==='action'?' (assistant unavailable)':grouped?' (player grouped)':' (unavailable or at limit)';
    return `<button type="button" data-show-control="${id}" title="${label+reason}" aria-label="${label+reason}"
      ${id==='mute'?'aria-pressed="'+muted+'"':''} ${pending||!calls[id]?'disabled':''}>
      <svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${icon}</svg></button>`;
  }).join('')+'</div>';
}

export async function sendShowCommand(hass, deviceId, links, action) {
  const target = showControls(hass, links).calls[action];
  if (typeof target !== 'string') throw Error('Control unavailable.');
  const result = await hass.callWS({
    type:'echo_unified/show_command', device_id:deviceId, action, expected_entity:target
  });
  if (result.requested) return 'Assistant requested';
  if (typeof result.muted === 'boolean') return result.muted ? 'Sendspin muted' : 'Sendspin unmuted';
  return 'Volume '+Math.round(result.level*100)+'%';
}
