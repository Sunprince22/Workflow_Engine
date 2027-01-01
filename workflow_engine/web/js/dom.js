// Small helpers for building the page. Text is always set as text, never as HTML.
export const $ = id => document.getElementById(id);

export function el(tag, text, { cls, ...rest } = {}) {
  const made = Object.assign(document.createElement(tag), rest);
  if (text !== undefined) made.textContent = text;
  if (cls) made.className = cls;
  return made;
}

export function row(...cells) {
  const made = el('tr');
  made.append(...cells.map(cell => { const td = el('td'); td.append(cell instanceof Node ? cell : String(cell ?? '')); return td; }));
  return made;
}

// A list of buttons to choose from. Keeps the keyboard focus where it was when the list is drawn again.
export function pickList(box, items, chosen, onPick, emptyText) {
  const focused = box.contains(document.activeElement) ? document.activeElement.dataset.id : null;
  box.replaceChildren(...items.map(item => {
    const button = el('button', undefined, { cls: 'pick', type: 'button', onclick: () => onPick(item.id) });
    button.dataset.id = item.id;
    button.setAttribute('aria-current', item.id === chosen);
    const state = el('span', item.state, { cls: 'state' });
    if (item.color) state.style.color = item.color;
    button.append(el('span', item.text), state);
    return button;
  }));
  if (!items.length) box.append(el('p', emptyText, { cls: 'soft' }));
  if (focused) [...box.children].find(b => b.dataset.id === focused)?.focus();
}

export function fillSelect(select, names) {
  if ([...select.options].map(o => o.value).join() === names.join()) return;
  const before = select.value;
  select.replaceChildren(...names.map(n => new Option(n, n)));
  if (names.includes(before)) select.value = before;
}

export function readJson(text, what) {
  try { return JSON.parse(text || '{}'); } catch (problem) { throw new Error(`${what} is not valid JSON: ${problem.message}`); }
}
