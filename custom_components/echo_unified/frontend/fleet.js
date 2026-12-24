export const ACTION_HOLD_MS = 500;

const usable = entity => !entity.hidden&&!entity.disabled&&entity.available&&entity.ui?.writable;

export function fleetControls(device){
 const entities=(device.entities||[]).filter(usable);
 const mute=entities.filter(entity=>entity.domain==='switch'&&entity.object_id==='mic_mute');
 const actions=entities.filter(entity=>entity.domain==='button'&&/^wake_assistant(?:_\d+)?$/.test(entity.object_id||''))
  .sort((a,b)=>slot(a)-slot(b)||a.entity_id.localeCompare(b.entity_id));
 const volume=device.controls?.volume;
 return {
  mute:mute.length===1?mute[0]:null,
  actions,
  volume:volume?.writable&&volume?.available&&volume?.step_writable?volume:null,
 };
}

function slot(entity){
 const match=(entity.object_id||'').match(/_(\d+)$/);
 return match?Number(match[1]):1;
}
