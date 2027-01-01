// Switches between pages, keeps them fresh, and shows problems in one place.
import { call, saveKey, SignInNeeded } from './api.js';
import { $ } from './dom.js';
import * as runs from './runs.js';
import * as schedules from './schedules.js';
import * as workflows from './workflows.js';

const PAGES = { runs, workflows, schedules };
const page = () => location.hash.slice(2) in PAGES ? location.hash.slice(2) : 'runs';
let signedOut = false;

function showPage() {
  $('sign-in').hidden = !signedOut;
  for (const name of Object.keys(PAGES)) $(name).hidden = signedOut || name !== page();
  for (const link of document.querySelectorAll('nav a')) link.hash === `#/${page()}` ? link.setAttribute('aria-current', 'page') : link.removeAttribute('aria-current');
}

async function refresh() {
  const [stats] = await Promise.all([call('/stats'), PAGES[page()].show()]);
  $('stats').textContent = `${stats.busy_workers} busy workers, ${stats.steps_waiting_for_a_worker} steps waiting`;
}

function report(problem) {
  if (problem instanceof SignInNeeded) { signedOut = true; showPage(); } else $('message').textContent = problem.message;
}

// Wraps a button press: do it, show any problem, then refresh the page.
const act = job => async () => {
  $('message').textContent = '';
  try { await job(); await refresh(); } catch (problem) { report(problem); }
};

async function keepFresh() {
  if (!signedOut && !document.hidden) {
    try {
      await refresh();
      if ($('message').textContent.startsWith('Cannot reach')) $('message').textContent = '';
    } catch (problem) { report(problem); }
  }
  setTimeout(keepFresh, 1000);
}

for (const each of Object.values(PAGES)) each.setUp(act);
$('sign-in').onsubmit = event => {
  event.preventDefault();
  saveKey($('key').value.trim());
  $('key').value = '';
  signedOut = false;
  showPage();
  act(async () => {})();
};
addEventListener('hashchange', () => { showPage(); act(async () => {})(); });
showPage();
keepFresh();
