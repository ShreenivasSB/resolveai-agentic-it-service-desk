// The token lives only in this module's memory for the current page.
let token = "";

export function setToken(value) {
  token = value.trim();
}

export async function request(path, { method = "GET", body, query } = {}) {
  const url = new URL(path, location.origin);
  if (url.origin !== location.origin) throw new Error("Invalid API address.");
  for (const [key, value] of Object.entries(query || {})) {
    if (value !== "") url.searchParams.set(key, value);
  }
  const headers = { Accept: "application/json" };
  if (token) headers.Authorization = "Bearer " + token;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let response;
  try {
    response = await fetch(url, {
      method, headers, body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store", credentials: "omit", redirect: "error"
    });
  } catch {
    throw new Error("Could not reach ResolveAI. Check the server connection and refresh before retrying.");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    const message = Array.isArray(detail)
      ? detail.map(item => item.msg).join("; ")
      : typeof detail === "string" ? detail : "Request failed.";
    const error = new Error(message + " (HTTP " + response.status + ")");
    error.status = response.status;
    throw error;
  }
  if (!data) throw new Error("The server returned an unreadable response.");
  return data;
}
export const post = (path, body) => request(path, { method: "POST", body });
