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
  // Companion registers notification actions from the original app name.
  // Renaming an HA entity or overriding a device label does not rename that action.
  const registration = links.registration?.toLowerCase().replace(/[^a-z0-9]+/g,'_').replace(/^_|_$/g,'');
  const notify = registration ? 'mobile_app_'+registration : links.notify?.replace(/^notify\./,'mobile_app_');
  const wake = links.wake ? active(states[links.wake]) :
    notify && active(states[links.notify]) && hass?.services?.notify?.[notify];
  const media = (service, extra={}) => ['media_player',service,{entity_id:links.player,...extra}];
  return {
    level: ready && Number.isFinite(level) ? level : null,
    muted: ready && muted === true,
    grouped,
    calls: {
      mute: canMute && media('volume_mute',{is_volume_muted:!muted}),
      down: step && level > 0 && media('volume_down'),
      up: step && level < 1 && media('volume_up'),
      action: wake && (links.wake ? ['button','press',{entity_id:links.wake}] :
        ['notify',notify,{message:'command_activity',data:{
          intent_action:'android.intent.action.ASSIST',
          intent_package_name:'io.homeassistant.companion.android.minimal'
        }}])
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

export async function sendShowCommand(getHass, links, action) {
  const before = showControls(getHass(),links);
  const call = before.calls[action];
  if (!Array.isArray(call)) throw Error('Control unavailable.');
  await getHass().callService(...call);
  if (action==='action') return 'Assistant requested';
  for (let i=0;i<40;i++) {
    const now = showControls(getHass(),links);
    if (action==='mute') {
      if (now.calls.mute && now.muted!==before.muted) return now.muted?'Sendspin muted':'Sendspin unmuted';
    } else if (now.level!==null && (action==='up'?now.level>before.level:now.level<before.level)) {
      return 'Volume '+Math.round(now.level*100)+'%';
    }
    await new Promise(resolve=>setTimeout(resolve,100));
  }
  throw Error('Player did not confirm the change.');
}
