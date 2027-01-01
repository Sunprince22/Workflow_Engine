// The Runs page: start one, watch it, stop it or carry it on.
import { call } from './api.js';
import { $, el, fillSelect, pickList, readJson, row } from './dom.js';
import { draw } from './graph.js';

let chosen = null;

export async function show() {
  const [workflows, runs] = await Promise.all([call('/workflows'), call('/runs')]);
  fillSelect($('workflow'), workflows.map(w => w.name));
  chosen ??= runs[0]?.id ?? null;
  pickList($('run-list'), runs.map(r => ({ id: r.id, text: `${r.workflow} ${r.id.slice(0, 5)}`, state: r.status.replace('_', ' '), color: `var(--${r.status})` })),
    chosen, id => { chosen = id; refresh(); }, 'No runs yet. Start one above.');
  if (!chosen) return;
  const run = await call(`/runs/${chosen}`);
  $('run-title').textContent = `${run.workflow} version ${run.version}: ${run.status.replace('_', ' ')}`;
  $('cancel').hidden = run.status !== 'running';
  $('retry').hidden = !['failed', 'undo_failed'].includes(run.status);
  $('run-graph').replaceChildren(draw(run.steps));
  $('events').replaceChildren(...run.events.toReversed().map(e =>
    row(el('span', `${(e.at - run.created_at).toFixed(1)} s`, { cls: 'soft' }), e.type.replaceAll('_', ' '), e.step_id, el('span', e.detail, { cls: 'soft' }))));
}

let refresh = () => {};

export function setUp(act) {
  refresh = act(async () => {});
  $('start').onclick = act(async () => {
    chosen = (await call('/runs', { method: 'POST', body: { workflow: $('workflow').value, input: readJson($('input').value, 'The input') } })).id;
  });
  $('cancel').onclick = act(() => call(`/runs/${chosen}/cancel`, { method: 'POST' }));
  $('retry').onclick = act(() => call(`/runs/${chosen}/retry`, { method: 'POST' }));
}
