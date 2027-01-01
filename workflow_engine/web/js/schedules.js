// The Schedules page.
import { call } from './api.js';
import { $, el, fillSelect, readJson, row } from './dom.js';

let act = null;
const time = seconds => `${new Date(seconds * 1000).toISOString().slice(0, 16).replace('T', ' ')} UTC`;

export async function show() {
  const [workflows, schedules] = await Promise.all([call('/workflows'), call('/schedules')]);
  fillSelect($('schedule-workflow'), workflows.map(w => w.name));
  $('schedule-list').replaceChildren(...schedules.map(s => row(s.name, s.workflow, s.cron, `next ${time(s.next_at)}`,
    el('button', 'Remove', { type: 'button', ariaLabel: `Remove ${s.name}`, onclick: act(() => call(`/schedules/${encodeURIComponent(s.name)}`, { method: 'DELETE' })) }))));
  if (!schedules.length) $('schedule-list').append(row(el('span', 'No schedules yet.', { cls: 'soft' })));
}

export function setUp(doThis) {
  act = doThis;
  $('add-schedule').onclick = act(async () => {
    await call('/schedules', { method: 'POST', body: { name: $('schedule-name').value, workflow: $('schedule-workflow').value, cron: $('cron').value, input: readJson($('schedule-input').value, 'The input') } });
    $('schedule-name').value = '';
  });
}
