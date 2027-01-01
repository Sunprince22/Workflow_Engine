// Talking to the server. The key is kept only until this tab is closed.
const KEY = 'workflow-engine-key';

export class SignInNeeded extends Error {}

export const saveKey = key => sessionStorage.setItem(KEY, key);

export async function call(path, { method = 'GET', body } = {}) {
  const headers = {};
  const key = sessionStorage.getItem(KEY);
  if (key) headers.authorization = `Bearer ${key}`;
  if (body !== undefined) headers['content-type'] = 'application/json';
  let answer;
  try {
    answer = await fetch(`/api${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    throw new Error('Cannot reach the engine. Is it running?');
  }
  if (answer.status === 204) return null;
  const data = await answer.json().catch(() => ({}));
  if (answer.status === 401) throw new SignInNeeded(data.error);
  if (!answer.ok) throw new Error(data.error || (Array.isArray(data.detail) && data.detail.map(d => `${d.loc.slice(1).join('.')}: ${d.msg}`).join('. ')) || `The server said no (${answer.status})`);
  return data;
}
