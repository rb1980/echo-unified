import {showControls,showRow,sendShowCommand} from './shows.js?v=0.5.17';
import {nativeAdmin} from './admin.js';
import {art} from './art.js?v=0.5.14';
import {audioPanel} from './audio.js?v=0.5.13';
import {entityCards} from './entities.js?v=0.5.13';
import {favoriteIds} from './favorites.js?v=0.5.13';
import {ACTION_HOLD_MS,fleetControls} from './fleet.js?v=0.5.14';
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export class EchoUnifiedPanel extends HTMLElement {
 constructor(){super();this.attachShadow({mode:'open'});this.data=null;this.error='';this.selected=null;this.generation=0;this.pending=new Set();this.messages=new Map();this.messageTimers=new Map();this.editing=false;this.interacting=false;this.renderDeferred=false;this.expanded=new Map();this.activePage=null;this.search='';this.offset=0;this.infoOffset=0;}
 set hass(value){const changed=this._hass?.connection!==value.connection;const roomsChanged=this._hass?.areas!==value.areas||this._hass?.devices!==value.devices;
  this._hass=value;if(changed&&this.isConnected)this.subscribe();
  else if(roomsChanged&&this.isConnected&&this.selected===null&&this.data)this.renderWhenIdle();
  else if(this.isConnected&&this.selected===null&&this.data?.show_links){
   const key=JSON.stringify(Object.keys(this.data.show_links).map(id=>showControls(value,this.showLinks(id))));
   if(key!==this.showKey){this.showKey=key;this.renderWhenIdle();}
  }}
 connectedCallback(){this.render();if(this._hass)this.subscribe();}
 disconnectedCallback(){this.generation++;this.unsubscribe?.();this.unsubscribe=null;this.messageTimers.forEach(clearTimeout);this.messageTimers.clear();}
 async subscribe(){const generation=++this.generation;this.unsubscribe?.();this.unsubscribe=null;this.error='';this.data=null;this.editing=false;this.render();
  this.shows=[];this.showError=false;this.loadShows(generation);
  try{const unsub=await this._hass.connection.subscribeMessage(data=>{if(generation===this.generation)this.receiveSnapshot(data);},{type:'echo_unified/subscribe'});if(generation!==this.generation)unsub();else this.unsubscribe=unsub;}
  catch(e){if(generation===this.generation){this.error=e.message||String(e);this.render();}}
 }
 async loadShows(generation){
  try{
   const registry=await this._hass.callWS({type:'config/device_registry/list'});
   if(generation!==this.generation)return;
   const candidates=registry.flatMap(device=>{
    if(device.disabled_by)return [];
    const identity=[device.manufacturer,device.model].map(s=>s?.trim().toLowerCase()).join('/');
    const gen=identity==='amzn/echo show 8'?1:identity==='amazon/echo show 8 (2nd generation)'?2:null;
    if(!gen)return [];
    return [{device,gen}];
   });
   const companion=d=>d.identifiers?.some(([domain])=>domain==='mobile_app');
   const entries=candidates.some(({device})=>!companion(device)&&device.config_entries?.length)
    ?await this._hass.callWS({type:'config_entries/get',domain:'mobile_app'}):[];
   if(generation!==this.generation)return;
   const mobile=new Set(entries.filter(e=>e.domain==='mobile_app').map(e=>e.entry_id));
   this.shows=candidates.filter(({device})=>companion(device)||device.config_entries?.some(id=>mobile.has(id)))
    .map(({device,gen})=>({id:device.id,area_id:device.area_id,registration:device.name,name:device.name_by_user||device.name||'Echo Show 8',gen})).sort((a,b)=>a.gen-b.gen);
  }catch{
   if(generation!==this.generation)return;
   this.showError=true;
  }
  if(this.data&&this.selected===null)this.renderWhenIdle();
 }
 roomLine(device){
  const record=this._hass?.devices?.[device.id];
  const area=record?record.area_id:device.area_id;
  const room=area?(this._hass?.areas?.[area]?.name||'Unknown'):'Unassigned';
  return `<p class="fleet-room" style="font-size:13px;color:inherit;margin-top:10px;overflow-wrap:anywhere"><span style="opacity:.7">Room · </span>${esc(room)}</p>`;
 }
 showLinks(id){
  const links=this.data?.show_links?.[id];
  if(!links?.notify)return links;
  const registration=this.shows?.find(show=>show.id===id)?.registration;
  return {...links,registration};
 }
 async runShow(id,action){
  if(this.pending.has(id)||!this.shows?.some(s=>s.id===id))return;
  this.pending.add(id);this.messages.delete(id);this.renderWhenIdle();
  try{
   const message=await sendShowCommand(()=>this._hass,this.showLinks(id),action);
   this.setMessage(id,message,1800);
  }catch(error){this.setMessage(id,error.message||'Show command failed.');}
  finally{this.pending.delete(id);if(this.isConnected)this.renderWhenIdle();}
 }
 showCard(show){
  const links=this.showLinks(show.id);
  const controls=showControls(this._hass,links);
  return `<article class="card" data-show-generation="${show.gen}" data-show-id="${esc(show.id)}">
   <div class="fleet-art show-art">${showRow(controls,this.pending.has(show.id))}
   <svg viewBox="0 26 200 152" aria-hidden="true">
    <ellipse cx="100" cy="164" rx="88" ry="6" fill="#000" opacity=".18"/>
    <rect x="4" y="36" width="192" height="128" rx="13" fill="#151c25" stroke="#516375" stroke-width="2"/>
    <circle cx="${show.gen===2?181:100}" cy="42" r="2.5" fill="#567389"/>
    <rect x="15" y="48" width="170" height="104" rx="4" fill="#194c72"/>
    <circle cx="137" cy="81" r="19" fill="#ffd28c"/>
    <path d="M15 116L62 75L119 124L159 96L185 113V148H15Z" fill="#448aa4"/>
    <path d="M15 128Q64 94 109 126T185 119V148Q185 152 181 152H19Q15 152 15 148Z" fill="#22656e"/>
   </svg></div>
   <a class="manage-card" style="text-decoration:none" href="/config/devices/device/${encodeURIComponent(show.id)}">
    <h2>${esc(show.name)}</h2><p>Echo Show 8 · Gen ${show.gen}</p>
    <span>${links?.wake?'VACA':'HA Companion'}${controls.level!==null?' · Sendspin '+Math.round(controls.level*100)+'%':controls.grouped?' · Grouped':' · Audio unavailable'}</span>${this.roomLine(show)}<span>Open in Home Assistant →</span>
   </a>${this.messages.has(show.id)?`<p class="fleet-message" role="status">${esc(this.messages.get(show.id))}</p>`:''}</article>`;
 }
 receiveSnapshot(data){
  this.data=data;
  this.error='';
  if(this.selected===null&&this.fleetMarkup(data.devices||[])===this.renderedFleet)return;
  this.renderWhenIdle();
 }
 fleetMarkup(devices){return devices.map((device,index)=>this.fleetCard(device,index)).join('')+
  (this.shows||[]).filter(show=>!devices.some(d=>d.id===show.id)).map(show=>this.showCard(show)).join('');}
 render(){const devices=this.data?.devices||[],selected=devices.find(d=>d.id===this.selected);
 this.renderedFleet=this.data&&!selected?this.fleetMarkup(devices):null;
 this.shadowRoot.innerHTML=`<style>@import url("/echo-unified-frontend/polish.css?v=0.5.17");
 :host{display:block;background:var(--primary-background-color,#081622);color:var(--primary-text-color,#e8f1f7);min-height:100%;font:15px/1.5 system-ui}*{box-sizing:border-box}.wrap{max-width:1300px;margin:auto;padding:28px}header{display:flex;justify-content:space-between;align-items:center;gap:16px}h1{margin:0;font-size:30px}p{color:var(--secondary-text-color,#9db1c1)}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:20px;margin-top:24px}.card,.detail{padding:24px;border:1px solid var(--divider-color,#294454);border-radius:18px;background:var(--card-background-color,#102431)}.native-admin{padding:20px;margin-top:20px;border:1px solid var(--divider-color,#294454);border-radius:14px}.admin-heading{display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap}.admin-heading h3{margin:4px 0}.admin-heading a{color:inherit;text-decoration:none}.software-info{display:flex;gap:20px;flex-wrap:wrap}.software-info dt{font-size:12px;opacity:.7}.software-info dd{margin:0;overflow-wrap:anywhere}.admin-address{font-size:13px;overflow-wrap:anywhere}.native-admin form{display:flex;gap:10px;flex-wrap:wrap;align-items:end;margin-top:12px}.native-admin input{display:block;padding:10px;width:340px;max-width:100%;background:var(--secondary-background-color);color:inherit;border:1px solid var(--divider-color);border-radius:6px}.settings-nav{display:flex;gap:8px;flex-wrap:wrap;margin:20px 0}.settings-nav button.active{background:var(--primary-color,#267b84);color:white}.entity-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px;margin:20px 0}.entity-card{border:1px solid var(--divider-color,#294454);border-radius:12px;padding:16px}.entity-card h4{margin:0 0 6px}.entity-card small{display:block;opacity:.7;margin-bottom:12px}.entity-card form{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.entity-card input,.entity-card select{max-width:100%;min-width:0;padding:8px;color:inherit;background:var(--secondary-background-color,#183340);border:1px solid var(--divider-color,#294454);border-radius:6px}.entity-card input[type=checkbox]{width:24px;height:24px}.entity-card select{width:100%}.entity-info{display:block;margin-top:12px;border:0;background:transparent;color:var(--primary-color,#76dcf2);text-decoration:underline}.settings-search{padding:10px;width:100%;max-width:450px;margin:12px 0}.pager{display:flex;gap:12px;align-items:center}.audio-panel{max-width:740px;padding:20px 0}.audio-control{display:block;margin:20px 0}.audio-control span{display:flex;justify-content:space-between;margin-bottom:8px}.audio-control input[type=range]{width:100%;accent-color:var(--primary-color,#76dcf2)}.audio-control input[type=checkbox]{width:24px;height:24px}.audio-control small{display:block;opacity:.75}.message{padding:12px;background:var(--secondary-background-color,#183340);border-radius:8px}button{font:inherit;color:inherit;cursor:pointer}button:focus-visible{outline:3px solid var(--primary-color,#76dcf2)}.card{text-align:center;width:100%}.card:hover{border-color:var(--primary-color,#76dcf2)}svg{width:170px;max-width:100%}.offline{opacity:.7}.tag{font-size:12px;text-transform:uppercase;letter-spacing:.06em}.toolbar{padding:8px 16px;border:1px solid var(--divider-color,#294454);border-radius:10px;background:transparent}.rows{overflow:auto}table{border-collapse:collapse;width:100%;text-align:left}td,th{padding:10px;border-bottom:1px solid var(--divider-color,#294454)}code{overflow-wrap:anywhere}h2{margin:12px 0}.notice{padding:16px;border-left:3px solid var(--primary-color,#76dcf2)}@media(max-width:600px){.wrap{padding:16px}header{align-items:start;flex-direction:column}}
 </style><main class="wrap"><header><div><div class="tag">Fleet administration${this.data?' · '+new Set([...devices,...(this.shows||[])].map(d=>d.id)).size+' devices':''}</div><h1>Echo Unified</h1></div><button class="toolbar" id="refresh">Refresh discovery</button></header>
 ${this.error?`<p role="alert">Discovery failed: ${esc(this.error)}</p>`:!this.data?'<p role="status">Reading Home Assistant device registries…</p>':''}
 ${this.showError&&!selected?'<p class="notice">Could not load Companion devices. Refresh discovery to retry.</p>':''}
 ${this.data&&!devices.length&&!this.shows?.length&&!this.showError?'<p class="notice">No recognized devices are registered yet. Adopt your device through its existing ESPHome or project integration, then refresh. Additional controller/API connection setup will be added separately.</p>':''}
 ${selected?this.details(selected):`<div class="grid">${this.renderedFleet??''}</div>`}
 </main>`;
 this.shadowRoot.querySelector('#refresh').onclick=()=>this.subscribe();
 this.shadowRoot.querySelectorAll('details[data-expand]').forEach(node=>{const name=node.dataset.expand;node.open=this.expandedOpen(name,node.open);node.addEventListener('toggle',()=>this.noteExpanded(name,node.open));});
 this.bindFleetControls(devices);
 this.shadowRoot.querySelectorAll('[data-show-control]').forEach(button=>{
  button.onclick=()=>this.runShow(button.closest('[data-show-id]').dataset.showId,button.dataset.showControl);
 });
 this.shadowRoot.querySelectorAll('[data-device]').forEach(b=>b.onclick=()=>{this.selected=b.dataset.device;this.activePage=null;this.search='';this.offset=0;this.infoOffset=0;this.render();});
 const back=this.shadowRoot.querySelector('#back');if(back)back.onclick=()=>{this.editing=false;this.selected=null;this.render();};
 this.shadowRoot.querySelectorAll('[data-page]').forEach(b=>b.onclick=()=>{this.activePage=b.dataset.page;this.search='';this.offset=0;this.infoOffset=0;this.editing=false;this.render();});
 this.shadowRoot.querySelectorAll('[data-star]').forEach(b=>b.onclick=event=>{event.preventDefault();this.toggleFavorite(b.dataset.star);});
 this.shadowRoot.querySelectorAll('[data-info-offset]').forEach(button=>button.onclick=()=>{this.infoOffset=Number(button.dataset.infoOffset);this.noteExpanded('readings',true);this.render();});
 const search=this.shadowRoot.querySelector('#entity-search');if(search)search.oninput=()=>{const position=search.selectionStart;this.search=search.value;this.editing=false;this.offset=0;this.render();const field=this.shadowRoot.querySelector('#entity-search');field.focus();field.setSelectionRange(position,position);};
 this.shadowRoot.querySelectorAll('[data-offset]').forEach(b=>b.onclick=()=>{this.offset=Number(b.dataset.offset);this.editing=false;this.render();});
 if(selected){const target=selected.id;
 this.shadowRoot.querySelectorAll('[data-entity-action]').forEach(button=>button.onclick=()=>this.writeEntity(target,button.dataset.entityAction,true));
 this.shadowRoot.querySelectorAll('[data-setup-entity]').forEach(b=>b.onclick=()=>this.writeEntity(target,b.dataset.setupEntity,b.dataset.setupOpen==='true'));
 const adminForm=this.shadowRoot.querySelector('#admin-url-form');if(adminForm){const field=this.shadowRoot.querySelector('#admin-url');field.oninput=()=>{this.editing=true;};adminForm.onsubmit=e=>{e.preventDefault();this.saveAdminUrl(target,field.value.trim());};this.shadowRoot.querySelector('#admin-url-reset').onclick=()=>this.saveAdminUrl(target,'');}

 this.shadowRoot.querySelectorAll('[data-entity-toggle]').forEach(input=>input.onchange=()=>this.writeEntity(target,input.dataset.entityToggle,input.checked));
 this.shadowRoot.querySelectorAll('[data-entity-form]').forEach(form=>{const field=form.querySelector('input,select');field.onfocus=()=>this.beginInteraction();field.onpointerdown=()=>this.beginInteraction();field.oninput=()=>{this.editing=true;};field.onblur=()=>setTimeout(()=>this.endInteraction(),0);form.onsubmit=event=>{event.preventDefault();this.editing=false;this.interacting=false;const row=selected.entities.find(e=>e.entity_id===form.dataset.entityForm);this.writeEntity(target,row.entity_id,row.domain==='number'?Number(field.value):field.value);};});}
 if(selected){const deviceId=selected.id;this.shadowRoot.querySelectorAll('[data-audio]').forEach(input=>{
  const role=input.dataset.audio;
  input.oninput=()=>{this.editing=true;const out=this.shadowRoot.querySelector(`[data-value="${role}"]`);if(out)out.textContent=role==='eq'?(input.checked?'On':'Off'):input.value+(role==='volume'?'%':' dB');};
  input.onchange=()=>{this.editing=false;this.writeAudio(deviceId,role,role==='eq'?input.checked:role==='volume'?Number(input.value)/100:Number(input.value));};
  input.onblur=()=>{if(this.editing){this.editing=false;this.render();}};
 });}

 }
 fleetCard(device,index){
  const controls=fleetControls(device),pending=this.pending.has(device.id),volume=controls.volume?.value;
  return `<article class="card ${device.available?'':'offline'}" data-fleet-device="${esc(device.id)}"><div class="fleet-art">${art('fleet-'+index,{mute:controls.mute,muted:controls.mute?.ui?.value===true,volume:controls.volume,actions:controls.actions.length,pending})}</div><button class="manage-card" data-device="${esc(device.id)}"><h2>${esc(device.name)}</h2><p>${esc(device.runtime)} · ${esc(device.model||'Model unknown')}</p><span>${device.available?'Available entities':'Unavailable / not loaded'}</span><p>${device.entities.length} entities · ${device.component_count} components${typeof volume==='number'?` · Volume ${Math.round(volume*100)}%`:''}</p>${this.roomLine(device)}<span>Manage device →</span></button>${this.messages.has(device.id)?`<p class="fleet-message" role="status">${esc(this.messages.get(device.id))}</p>`:''}</article>`;
 }
 bindFleetControls(devices){
  const byId=new Map(devices.map(device=>[device.id,device]));
  this.shadowRoot.querySelectorAll('[data-fleet-device]').forEach(card=>{
   const device=byId.get(card.dataset.fleetDevice);if(!device)return;
   const controls=fleetControls(device);
   const mute=card.querySelector('[data-fleet-control="mute"]');
   this.bindFleetClick(mute,()=>this.writeEntity(device.id,controls.mute.entity_id,controls.mute.ui?.value!==true));
   for(const direction of [-1,1]){
    const name=direction>0?'volume-up':'volume-down';
    this.bindFleetClick(card.querySelector(`[data-fleet-control="${name}"]`),()=>this.stepVolume(device.id,direction));
   }
   const action=card.querySelector('[data-fleet-control="action"]');
   if(action?.getAttribute('aria-disabled')!=='true'&&controls.actions.length){
    let timer=0,held=false;
    const cancel=()=>{clearTimeout(timer);timer=0;held=false;action.dataset.lit='false';this.endInteraction();};
    action.onpointerdown=event=>{if(event.button!==0)return;event.preventDefault();this.beginInteraction();held=false;timer=setTimeout(()=>{held=true;action.dataset.lit='true';},ACTION_HOLD_MS);};
    action.onpointerup=event=>{if(!timer)return;event.preventDefault();clearTimeout(timer);timer=0;const chosen=controls.actions[held&&controls.actions.length>1?1:0];held=false;action.dataset.lit='false';this.endInteraction();this.writeEntity(device.id,chosen.entity_id,true);};
    action.onpointerleave=cancel;action.onpointercancel=cancel;
    action.onkeydown=event=>{if((event.key==='Enter'||event.key===' ')&&!event.repeat){event.preventDefault();this.writeEntity(device.id,controls.actions[0].entity_id,true);}};
   }
  });
 }
 bindFleetClick(element,handler){
  if(!element||element.getAttribute('aria-disabled')==='true')return;
  element.onclick=event=>{event.preventDefault();handler();};
  element.onkeydown=event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();handler();}};
 }
 renderWhenIdle(){if(this.editing||this.interacting){this.renderDeferred=true;return false;}this.renderDeferred=false;this.render();return true;}
 beginInteraction(){this.interacting=true;}
 endInteraction(){this.interacting=false;if(!this.editing&&this.renderDeferred&&this.isConnected)this.renderWhenIdle();}
 // A full re-render replaces the elements, so a <details> the operator opened
 // would snap back to its default. Remember the choice per device, page and
 // section, and re-apply it after each render.
 expandKey(name){return `${this.selected||''}:${this.activePage||''}:${name}`;}
 expandedOpen(name,fallback){const key=this.expandKey(name);return this.expanded.has(key)?this.expanded.get(key):fallback;}
 noteExpanded(name,open){this.expanded.set(this.expandKey(name),open);}
 async toggleFavorite(entityId){
  const device=this.data?.devices.find(d=>d.id===this.selected);if(!device||!entityId)return;
  const current=favoriteIds(this.data,device);const starred=!current.includes(entityId);
  const next=starred?[...current,entityId]:current.filter(id=>id!==entityId);
  const previous=this.data.favorites;
  // Update optimistically; the server's push replaces this with the stored
  // per-user list, which keeps other browsers and tabs consistent.
  this.data={...this.data,favorites:{...(previous||{}),[device.id]:next}};
  this.updateStars(entityId,starred);
  if(this.activePage==='favorites')this.render();
  try{await this._hass.callWS({type:'echo_unified/set_favorites',device_id:device.id,entity_ids:next});}
  catch(e){this.data={...this.data,favorites:previous};if(this.activePage==='favorites')this.render();else this.updateStars(entityId,!starred);this.setMessage(device.id,e.message||String(e));this.renderWhenIdle();}
 }
 updateStars(entityId,starred){
  this.shadowRoot.querySelectorAll('[data-star]').forEach(button=>{
   if(button.dataset.star!==entityId)return;
   const action=`${starred?'Remove':'Add'} ${button.dataset.starName||'control'} ${starred?'from':'to'} Favorites`;
   button.classList.toggle('active',starred);button.setAttribute('aria-pressed',String(starred));button.setAttribute('aria-label',action);button.title=action;
  });
 }
 setMessage(deviceId,text,clearAfter=0){
  const existing=this.messageTimers.get(deviceId);if(existing)clearTimeout(existing);
  this.messageTimers.delete(deviceId);this.messages.set(deviceId,text);
  if(clearAfter)this.messageTimers.set(deviceId,setTimeout(()=>{this.messageTimers.delete(deviceId);if(this.messages.get(deviceId)===text){this.messages.delete(deviceId);if(this.isConnected)this.renderWhenIdle();}},clearAfter));
 }
 async saveAdminUrl(deviceId,url){
  this.editing=false;
  try{await this._hass.callWS({type:'echo_unified/set_admin_url',device_id:deviceId,url});this.setMessage(deviceId,'Admin link saved.',1800);await this.subscribe();}
  catch(e){this.setMessage(deviceId,e.message||String(e));this.render();}
 }
 async writeAudio(deviceId,role,value){
  if(this.pending.has(deviceId))return;
  this.pending.add(deviceId);this.messages.set(deviceId,'Applying change and waiting for device state…');this.render();
  try{
   const result=await this._hass.callWS({type:'echo_unified/set_audio',device_id:deviceId,role,value});
   if(!result.confirmed)throw new Error('Device state did not confirm the change.');
   const device=this.data?.devices.find(d=>d.id===deviceId);
   if(device?.controls[role])device.controls[role].value=result.value;
   this.setMessage(deviceId,'Confirmed by Home Assistant state readback.',1800);
  }catch(e){this.setMessage(deviceId,e.message||String(e));}
  finally{this.pending.delete(deviceId);if(this.isConnected)this.render();}
 }
 async stepVolume(deviceId,direction){
  if(this.pending.has(deviceId))return;
  this.pending.add(deviceId);this.messages.set(deviceId,direction>0?'Turning volume up…':'Turning volume down…');this.render();
  try{
   const result=await this._hass.callWS({type:'echo_unified/step_volume',device_id:deviceId,direction});
   if(!result.confirmed)throw new Error('Device state did not confirm the volume change.');
   const control=this.data?.devices.find(device=>device.id===deviceId)?.controls?.volume;
   if(control)control.value=result.value;
   this.setMessage(deviceId,`Volume ${Math.round(result.value*100)}%.`,1800);
  }catch(e){this.setMessage(deviceId,e.message||String(e));}
  finally{this.pending.delete(deviceId);if(this.isConnected)this.render();}
 }
 async writeEntity(deviceId,entityId,value){
  if(this.pending.has(deviceId))return;
  this.pending.add(deviceId);this.messages.set(deviceId,'Sending request…');this.render();
  try{const result=await this._hass.callWS({type:'echo_unified/set_entity',device_id:deviceId,entity_id:entityId,value});
   if(result.executed){this.setMessage(deviceId,'Action sent successfully.',1800);return;}
   if(!result.confirmed)throw new Error('Change was not confirmed.');
   const row=this.data?.devices.find(d=>d.id===deviceId)?.entities.find(e=>e.entity_id===entityId);if(row?.ui)row.ui.value=result.value;
   this.setMessage(deviceId,'Confirmed by Home Assistant state readback.',1800);
  }catch(e){this.setMessage(deviceId,e.message||String(e));}
  finally{this.pending.delete(deviceId);if(this.isConnected)this.render();}
 }
 details(d){
  const pages=[{id:'favorites',title:'Favorites'},...(d.pages||[{id:'audio',title:'Audio'}]),{id:'administration',title:'Administration'}];const audioPage=d.audio_page||'audio';
  if(!pages.some(p=>p.id===this.activePage))this.activePage='favorites';
  const favorites=new Set(favoriteIds(this.data,d));
  const onFavorites=this.activePage==='favorites';
  const radio=Object.entries(d.controls);
  const favoriteAudio=radio.filter(([,c])=>favorites.has(c.entity_id));
  const audioIds=new Set(radio.map(([,c])=>c.entity_id));
  const query=onFavorites?'':this.search;
  const pageEntities=d.entities.filter(e=>!e.hidden&&!e.disabled&&!audioIds.has(e.entity_id)&&(onFavorites?favorites.has(e.entity_id):e.ui?.page===this.activePage)&&(!query||`${e.name} ${e.component||''} ${e.domain}`.toLowerCase().includes(query.toLowerCase())));
  const informational=new Set(['sensor','binary_sensor','event','device_tracker']);
  const readings=pageEntities.filter(entity=>informational.has(entity.domain));
  const settings=pageEntities.filter(entity=>entity.ui?.writable&&entity.domain!=='button');
  const actions=pageEntities.filter(entity=>entity.domain==='button');
  const rows=settings.sort((a,b)=>Number(b.available)-Number(a.available)||a.name.localeCompare(b.name));
  actions.sort((a,b)=>Number(b.available)-Number(a.available)||a.name.localeCompare(b.name));
  this.infoOffset=Math.min(this.infoOffset,Math.max(0,Math.floor((readings.length-1)/8)*8));
  const count=rows.length;this.offset=Math.min(this.offset,Math.max(0,Math.floor((count-1)/24)*24));
  const favoritesEmpty=onFavorites&&!favoriteAudio.length&&!count&&!actions.length&&!readings.length;
  const searchField=onFavorites||this.activePage==='administration'?'':`<label class="search-label">Find a control on this page<br><input class="settings-search" type="search" id="entity-search" value="${esc(this.search)}" placeholder="Search controls"></label>`;
  return `<section class="detail"><button class="toolbar" id="back">← Fleet</button><h2>${esc(d.name)}</h2><p>${esc(d.runtime)} · ${esc(d.version||'Version unknown')}</p>
  <nav class="settings-nav" aria-label="Settings pages">${pages.map(p=>`<button class="toolbar ${this.activePage===p.id?'active':''}" data-page="${esc(p.id)}" aria-pressed="${this.activePage===p.id}">${esc(p.title)}</button>`).join('')}</nav>
  ${this.activePage==='administration'?nativeAdmin(d,this.pending.has(d.id)):''}
  ${this.activePage===audioPage?audioPanel(d,this.pending.has(d.id),favorites):''}
  ${onFavorites?audioPanel(d,this.pending.has(d.id),favorites,{entries:favoriteAudio,title:'Speaker',compact:true,empty:''}):''}
  ${this.messages.has(d.id)?`<p class="message" role="status">${esc(this.messages.get(d.id))}</p>`:''}
  ${favoritesEmpty?'<p class="notice">Star a control on any page to keep it here. Volume, microphone mute and wake-word settings are starred by default.</p>':''}
  ${this.activePage!=='administration'?`${searchField}
  <div class="entity-grid">${entityCards(rows.slice(this.offset,this.offset+24),this.pending.has(d.id),favorites)}</div>
  ${count>24?`<div class="pager"><button class="toolbar" data-offset="${Math.max(0,this.offset-24)}" ${this.offset===0?'disabled':''}>Previous</button><span>${this.offset+1}–${Math.min(count,this.offset+24)} of ${count}</span><button class="toolbar" data-offset="${this.offset+24}" ${this.offset+24>=count?'disabled':''}>Next</button></div>`:''}
  ${count===0&&!onFavorites&&this.activePage!==audioPage?'<p>No matching settings on this page.</p>':''}
  ${actions.length?`<section class="actions-section"><h3>Actions</h3><div class="actions-grid">${entityCards(actions,this.pending.has(d.id),favorites)}</div></section>`:''}
  ${readings.length?`<details class="readings" id="readings" data-expand="readings" ${this.expandedOpen('readings',onFavorites)?'open':''}><summary>Status & readings <span>${readings.length}</span></summary><div class="entity-grid">${entityCards(readings.slice(this.infoOffset,this.infoOffset+8),true,favorites)}</div>${readings.length>8?`<div class="pager"><button class="toolbar" data-info-offset="${Math.max(0,this.infoOffset-8)}" ${this.infoOffset===0?'disabled':''}>Previous</button><span>${this.infoOffset+1}–${Math.min(readings.length,this.infoOffset+8)} of ${readings.length}</span><button class="toolbar" data-info-offset="${this.infoOffset+8}" ${this.infoOffset+8>=readings.length?'disabled':''}>Next</button></div>`:''}</details>`:''}`:''}
  ${this.activePage==='administration'?`<details data-expand="inventory"><summary>Entity inventory and diagnostics</summary><div class="rows"><table><thead><tr><th>Entity</th><th>Declared role</th><th>Availability</th></tr></thead><tbody>${d.entities.map(e=>`<tr><td>${esc(e.name)}</td><td>${esc(e.object_id||'Not resolved')}</td><td>${e.disabled?'Disabled':e.hidden?'Hidden':e.available?'Available':'Unavailable'}</td></tr>`).join('')}</tbody></table></div></details>`:''}</section>`;
 }

}
if(!customElements.get('echo-unified-panel'))customElements.define('echo-unified-panel',EchoUnifiedPanel);
