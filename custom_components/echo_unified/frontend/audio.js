import {starButton} from './favorites.js?v=0.5.13';
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const labels={volume:'Volume',gain:'Speaker gain',eq:'Speaker EQ',bass:'Bass',treble:'Treble'};

export function audioPanel(device,pending,favorites,options={}){
 const controls=(options.entries||Object.entries(device.controls)).filter(([role])=>typeof role==="string" && Object.hasOwn(labels,role));
 const empty=options.empty===undefined?'<p class="notice">No verified audio controls are exposed by this device.</p>':esc(options.empty);
 if(!controls.length)return empty;
 return `<section class="audio-panel${options.compact?' favorites-audio':''}"><h3>${esc(options.title||'Speaker settings')}</h3>${controls.map(([role,c])=>{
 const unavailable=!c.writable||!c.available||pending||(['bass','treble'].includes(role)&&device.controls.eq?.value!==true);
 const input=role==='eq'?`<input type="checkbox" data-audio="eq" ${c.value?'checked':''} ${unavailable?'disabled':''}>`:`<input type="range" data-audio="${esc(role)}" min="${role==='volume'||role==='gain'?0:-6}" max="${role==='volume'?100:6}" step="1" value="${role==='volume'?Math.round((c.value??0)*100):esc(c.value??0)}" ${unavailable?'disabled':''}>`;
 const value=c.value===undefined?'Unavailable':role==='eq'?(c.value?'On':'Off'):role==='volume'?`${Math.round(c.value*100)}%`:`${c.value} dB`;
 return `<div class="audio-row">${starButton(c.entity_id,labels[role],favorites?.has(c.entity_id)===true)}<label class="audio-control"><span>${labels[role]} <output data-value="${esc(role)}">${esc(value)}</output></span>${input}${!c.writable?`<small>${esc(c.reason||'Control not available')}</small>`:''}</label></div>`;
 }).join('')}${options.compact?'':'<p>Volume and hardware gain are separate. Bass and treble apply while Speaker EQ is enabled.</p>'}</section>`;
}
