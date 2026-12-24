// Dot geometry and hardware-button behavior adapted from EchoLocal src/art.ts,
// Copyright (c) 2026 Yuri Gelfand, MIT.
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function annulus(outer,inner,from,to){const at=(r,deg)=>{const a=deg*Math.PI/180;return [(100+r*Math.cos(a)).toFixed(2),(100+r*Math.sin(a)).toFixed(2)]};const [x0,y0]=at(outer,from),[x1,y1]=at(outer,to),[x2,y2]=at(inner,to),[x3,y3]=at(inner,from);return `M${x0} ${y0}A${outer} ${outer} 0 0 1 ${x1} ${y1}L${x2} ${y2}A${inner} ${inner} 0 0 0 ${x3} ${y3}Z`;}

function button(x,y,glyph,control,label,{enabled=true,lit=false}={}){
 const disabled=enabled?'':' aria-disabled="true"';
 const focus=enabled?' tabindex="0"':'';
 return `<g class="fleet-button" data-fleet-control="${control}" data-lit="${lit}" transform="translate(${x} ${y})" role="button"${focus}${disabled} aria-label="${esc(label)}"><circle class="face" r="13"/>${glyph}</g>`;
}

export function art(id,state={}){
 const muted=state.muted===true,pending=state.pending===true;
 const muteEnabled=!!state.mute&&!pending,volumeEnabled=!!state.volume&&!pending,actionEnabled=Number(state.actions||0)>0&&!pending;
 const mic=`<g class="glyph"><path d="M-2.6 -5.2a2.6 2.6 0 0 1 5.2 0v4a2.6 2.6 0 0 1-5.2 0z M-4.6 -.6a4.6 4.6 0 0 0 9.2 0M0 3.8v2.6"/>${muted?'<path class="mute-slash" d="M-6.4 6.4L6.4 -6.4"/>':''}</g>`;
 return `<svg viewBox="0 0 200 200" role="img" aria-label="Echo Dot viewed from above"><defs><radialGradient id="top-${esc(id)}" cx="38%" cy="30%" r="78%"><stop offset="0%" stop-color="#65717b"/><stop offset="100%" stop-color="#303a43"/></radialGradient></defs><circle cx="100" cy="100" r="97" fill="#202b33" stroke="#72818c" stroke-width="1"/>${Array.from({length:12},(_,i)=>`<path d="${annulus(93,82,-90+30*i+1.1,-90+30*(i+1)-1.1)}" fill="#42515c"/>`).join('')}<circle cx="100" cy="100" r="79" fill="url(#top-${esc(id)})" stroke="#72818c"/>${button(100,54,'<g class="glyph"><path d="M-4.5 0h9M0 -4.5v9"/></g>','volume-up','Volume up',{enabled:volumeEnabled})}${button(146,100,'<g class="glyph"><circle r="4.5"/></g>','action',Number(state.actions||0)>1?'Wake assistant 1; hold for assistant 2':'Action button',{enabled:actionEnabled})}${button(100,146,'<g class="glyph"><path d="M-4.5 0h9"/></g>','volume-down','Volume down',{enabled:volumeEnabled})}${button(54,100,mic,'mute',muted?'Unmute microphone':'Mute microphone',{enabled:muteEnabled,lit:muted})}</svg>`;
}
