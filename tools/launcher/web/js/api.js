/* HTTP-клієнт лаунчера: GET / POST (X-Launcher). `gone` — сервер не відповів узагалі. */

export class ApiError extends Error {
  constructor(message, { status = 0, body = null, gone = false } = {}) {
    super(message);
    Object.assign(this, { status, body, gone });
  }
}

async function call(path, init) {
  let r;
  try { r = await fetch(path, { cache: "no-store", ...init }); } catch { throw new ApiError("Лаунчер не відповідає.", { gone: true }); }
  let body = null;
  try { body = await r.json(); } catch { /* не JSON: нижче покажемо загальний текст */ }
  if (!r.ok || body === null) throw new ApiError(body?.error || "Щось пішло не так. Спробуйте ще раз.", { status: r.status, body });
  return body;
}

export const get = (path) => call(path);

export const post = (path, data = {}) => call(path, {
  method: "POST", headers: { "X-Launcher": "1", "Content-Type": "application/json" }, body: JSON.stringify(data),
});
