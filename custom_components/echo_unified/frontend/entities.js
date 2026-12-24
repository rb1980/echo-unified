import {starButton} from './favorites.js?v=0.5.13';

const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, character => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[character]));

export function entityCards(rows, pending, favorites) {
 return rows.map(entity => {
  const ui = entity.ui || {};
  const id = escapeHtml(entity.entity_id);
  const name = escapeHtml(entity.name);
  const disabled = pending || !ui.writable ? 'disabled' : '';
  const unit = escapeHtml(entity.metadata.unit_of_measurement || '');
  let control;
  if (ui.widget === 'action') {
   control = `<button class="toolbar action-button" data-entity-action="${id}" ${disabled}>${name}</button>`;
  } else if (ui.widget === 'toggle') {
   control = `<input aria-label="${name}" type="checkbox" data-entity-toggle="${id}" ${ui.value ? 'checked' : ''} ${disabled}>`;
  } else if (ui.widget === 'number' || ui.widget === 'slider') {
   control = `<form data-entity-form="${id}"><input aria-label="${name}" type="number" min="${escapeHtml(ui.min)}" max="${escapeHtml(ui.max)}" step="${escapeHtml(ui.step)}" value="${escapeHtml(ui.value ?? '')}" ${disabled}><span class="unit">${unit}</span><button class="toolbar" ${disabled}>Apply</button></form>`;
  } else if (ui.widget === 'select') {
   const options = ui.options.map(option => `<option value="${escapeHtml(option)}" ${ui.value === option ? 'selected' : ''}>${escapeHtml(option)}</option>`).join('');
   control = `<form data-entity-form="${id}"><select aria-label="${name}" ${disabled}>${options}</select><button class="toolbar" ${disabled}>Apply</button></form>`;
  } else if (ui.widget === 'reading') {
   const value = ui.value === undefined ? '—' : typeof ui.value === 'boolean' ? (ui.value ? 'On' : 'Off') : `${ui.value} ${entity.metadata.unit_of_measurement || ''}`;
   control = `<output>${escapeHtml(value)}</output>`;
  } else control = '';
  const star = starButton(entity.entity_id, entity.name, favorites?.has(entity.entity_id) === true);
  const label = `<div class="setting-name">${star}${ui.widget === 'action' ? '' : name}</div>`;
  return `<div class="setting-row ${ui.widget === 'action' ? 'action-row' : ''}">${label}<div class="setting-control">${control}${!entity.available ? '<span class="availability">Unavailable</span>' : ''}</div></div>`;
 }).join('');
}
