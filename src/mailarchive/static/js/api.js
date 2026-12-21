/* API client: ONLY place that calls fetch. */

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function send(url, options) {
  const resp = await fetch(url, options);
  if (!resp.ok) {
    throw new ApiError(`${resp.status} ${resp.statusText}`, resp.status);
  }
  return resp;
}

async function request(url, options = {}) {
  return (await send(url, options)).json();
}

// Also starts the first ingestion server-side when there is no index.
export function getMe(signal) {
  return request("/api/me", { signal });
}

export function listLabels(signal) {
  return request("/api/labels", { signal });
}

// label, cursor: optional.
export function listThreads({ query, label, cursor }, signal) {
  const params = new URLSearchParams({ q: query });
  if (label) params.set("label", label);
  if (cursor) params.set("cursor", cursor);
  return request(`/api/threads?${params}`, { signal });
}

export function getThread(key, signal) {
  return request(`/api/threads/${encodeURIComponent(key)}`, { signal });
}

export function startIngest() {
  return request("/api/ingest", { method: "POST" });
}

export function getIngestStatus(signal) {
  return request("/api/ingest/status", { signal });
}

// view: BodyView.
export async function getText(messageKey, view, signal) {
  const url = `/api/messages/${encodeURIComponent(messageKey)}/text?view=${view}`;
  return (await send(url, { signal })).text();
}

// view: BodyView.
export function htmlUrl(messageKey, view) {
  return `/api/messages/${encodeURIComponent(messageKey)}/html?view=${view}`;
}

export function attachmentUrl(messageKey, number) {
  return `/api/messages/${encodeURIComponent(messageKey)}/attachments/${number}`;
}
