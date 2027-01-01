// Draws the steps of a workflow from left to right.
const NS = 'http://www.w3.org/2000/svg';
const BOX = { width: 156, height: 58 }, GAP = { x: 54, y: 20 }, EDGE = 10;

function svg(tag, attributes, text) {
  const made = document.createElementNS(NS, tag);
  for (const [name, value] of Object.entries(attributes)) made.setAttribute(name, value);
  if (text !== undefined) made.textContent = text;
  return made;
}

// Each step goes in the column after the last step it needs.
export function layout(steps) {
  const byId = new Map(steps.map(s => [s.id, s])), column = new Map(), used = [], place = new Map();
  const columnOf = id => {
    if (!column.has(id)) column.set(id, Math.max(-1, ...byId.get(id).needs.map(columnOf)) + 1);
    return column.get(id);
  };
  for (const step of steps) {
    const c = columnOf(step.id), r = used[c] = (used[c] ?? -1) + 1;
    place.set(step.id, { x: EDGE + c * (BOX.width + GAP.x), y: EDGE + r * (BOX.height + GAP.y) });
  }
  const rows = Math.max(...used) + 1;
  return { place, width: 2 * EDGE + used.length * (BOX.width + GAP.x) - GAP.x, height: 2 * EDGE + rows * (BOX.height + GAP.y) - GAP.y };
}

export function draw(steps) {
  const { place, width, height } = layout(steps);
  const picture = svg('svg', { width, height, role: 'img', 'aria-label': steps.map(s => `${s.id}${s.status ? ` is ${s.status}` : ''}`).join(', ') });
  for (const step of steps) for (const need of step.needs) {
    const from = place.get(need), to = place.get(step.id);
    const x = from.x + BOX.width, y = from.y + BOX.height / 2, z = to.y + BOX.height / 2, bend = (to.x - x) / 2;
    picture.append(svg('path', { d: `M${x} ${y}C${x + bend} ${y} ${to.x - bend} ${z} ${to.x} ${z}`, fill: 'none', stroke: '#c6ccd7', 'stroke-width': 2 }));
  }
  for (const step of steps) {
    const { x, y } = place.get(step.id), color = step.status ? `var(--${step.status})` : 'var(--soft)';
    const note = step.status ? step.status + (step.attempts > 1 ? `, attempt ${step.attempts}` : '') : step.when ? 'only if a check passes' : step.task;
    const box = svg('g', {});
    box.append(
      svg('title', {}, `${step.id}: ${step.error || note}`),
      svg('rect', { ...BOX, x, y, rx: 9, fill: 'var(--card)', stroke: color, 'stroke-width': step.status === 'running' ? 3 : 1.6, 'stroke-dasharray': step.status === 'skipped' || (!step.status && step.when) ? '5 4' : 'none' }),
      svg('text', { x: x + 12, y: y + 24, fill: 'var(--ink)' }, short(step.id, 18)),
      svg('text', { x: x + 12, y: y + 43, fill: color, class: 'small' }, short(note, 23)));
    picture.append(box);
  }
  return picture;
}

const short = (text, most) => text.length > most ? `${text.slice(0, most - 1)}…` : text;
