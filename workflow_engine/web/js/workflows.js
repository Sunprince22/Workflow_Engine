// The Workflows page: change the steps as text and see the picture change.
import { call } from './api.js';
import { $, pickList, readJson } from './dom.js';
import { draw } from './graph.js';

const EXAMPLE = { name: 'my_workflow', steps: [{ id: 'first', task: 'my.task' }, { id: 'second', task: 'my.task', needs: ['first'] }] };
let known = [], chosen = null, checkNumber = 0, timer = null;

export async function show() {
  known = await call('/workflows');
  list();
  if (!$('definition').value) known.length ? open(known[0].name) : write(EXAMPLE);
}

function list() {
  pickList($('workflow-list'), known.map(w => ({ id: w.name, text: w.name, state: `version ${w.version}` })), chosen, open, 'No workflows yet.');
}

function open(name) {
  const { version, ...definition } = known.find(w => w.name === name);
  chosen = name;
  write(definition);
  list();
}

function write(definition) {
  $('definition').value = JSON.stringify(definition, null, 2);
  check();
}

// Ask the server whether the text is valid. Only the newest answer is shown, in case an older one arrives late.
async function check() {
  const mine = ++checkNumber;
  try {
    const good = await call('/workflows/check', { method: 'POST', body: readJson($('definition').value, 'This') });
    if (mine !== checkNumber) return;
    $('edit-graph').replaceChildren(draw(good.steps));
    verdict('This workflow is valid.', false);
  } catch (problem) {
    if (mine === checkNumber) verdict(problem.message, true);
  }
}

function verdict(text, bad) {
  $('verdict').textContent = text;
  $('verdict').style.color = bad ? 'var(--failed)' : 'var(--done)';
}

export function setUp(act) {
  $('definition').oninput = () => { clearTimeout(timer); timer = setTimeout(check, 300); };
  $('new-workflow').onclick = () => { chosen = null; write(EXAMPLE); list(); };
  $('save').onclick = act(async () => {
    const saved = await call('/workflows', { method: 'POST', body: readJson($('definition').value, 'This') });
    chosen = saved.name;
    verdict(`Saved as version ${saved.version}.`, false);
  });
}
