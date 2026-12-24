const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export function nativeAdmin(d,pending){
 const a=d.native_admin;if(!a)return '';
 const source={ha_configuration_url:'Advertised by Home Assistant',esphome_advertised:'Advertised by ESPHome',runtime_default:'Default address — unverified',user_configured:'Custom admin address'}[a.url_source]||'Address not discovered';
 const s=a.setup;
 let href='', warning='';
 if (typeof a.url==='string' && !/[\p{C}\s\\]/u.test(a.url)) {
  if (/^\/hassio\/ingress\/[a-zA-Z0-9_-]+$/.test(a.url)) href=a.url;
  else try {
   const url=new URL(a.url);
   if (['http:','https:'].includes(url.protocol) && !url.username && !url.password && !url.search && !url.hash) {
    href=url.href;
    const external=url.origin!==globalThis.location?.origin;
    if (external) warning='This link opens outside Home Assistant. Verify the destination before signing in.';
    if (url.protocol==='http:') warning+=' This link uses unencrypted HTTP.';
   }
  } catch { /* Suppress malformed links. */ }
 }
 return `<section class="native-admin" aria-label="Firmware and native administration">
 <div class="admin-heading"><div><span class="tag">Device software</span><h3>${esc(a.implementation)}</h3></div>${href?`<a class="toolbar" href="${esc(href)}" target="_blank" rel="noopener noreferrer">Open ${a.implementation==='EchoMuse'?'controller dashboard':'native admin'} ↗</a>`:''}</div>
 <dl class="software-info"><div><dt>Reported software</dt><dd>${esc(a.reported_software||'Not reported')}</dd></div><div><dt>Underlying OS</dt><dd>${esc(a.os||'Not reported by this connection')}</dd></div>${a.project?`<div><dt>ESPHome project</dt><dd>${esc(a.project)}${a.project_version?` · ${esc(a.project_version)}`:''}</dd></div>`:''}${a.api_version?`<div><dt>ESPHome API software</dt><dd>${esc(a.api_version)}</dd></div>`:''}</dl>
 ${warning?`<p class="notice" role="note">${esc(warning)}</p>`: ''}
 <p class="admin-address">${esc(source)}${href?` · ${esc(href)}`:''}<br>Reachability and browser authorization have not been checked.</p>
 ${a.implementation==='TECHO5'?`<div class="setup-access"><strong>Setup listener: ${s?.open===true?'open':s?.open===false?'closed':'state unavailable'}</strong>${s?` <button class="toolbar" data-setup-entity="${esc(s.entity_id)}" data-setup-open="${s.open!==true}" ${!s.writable||pending?'disabled':''}>${s.open===true?'Close setup access':'Open setup listener'}</button>`:'<p>Setup control not discovered. Open setup from the device; on a Dot, hold its action button.</p>'}</div>`:''}
 <p>${esc(a.hint)}</p>
 <details data-expand="admin-address"><summary>Change admin address</summary><p>This address is shared with all administrators. Enter a full HTTP or HTTPS URL without credentials, query strings or fragments. Relative ingress paths cannot be saved.</p><form id="admin-url-form"><label>Admin URL<input type="url" id="admin-url" placeholder="https://controller.example/" value="${a.url_source==='user_configured'?esc(a.url):''}" maxlength="2048"></label><button class="toolbar" type="submit">Save address</button><button class="toolbar" id="admin-url-reset" type="button">Use detected address</button></form></details>
 </section>`;
}
