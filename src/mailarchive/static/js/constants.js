/* Constants and enums. */

export const RoutePath = Object.freeze({
  ALL: "",
  LABEL: "l",
  THREAD: "t",
});

// Mirrors IngestStatus and IngestPhase in types.py.
export const IngestStatus = Object.freeze({
  IDLE: "idle",
  QUEUED: "queued",
  RUNNING: "running",
  FAILED: "failed",
});

export const IngestPhase = Object.freeze({
  READING: "reading",
  FINALIZING: "finalizing",
});

// Mirrors LabelKind in types.py.
export const LabelKind = Object.freeze({
  SYSTEM: "system",
  USER: "user",
});

// Mirrors BodyView and ContentType in types.py.
export const BodyView = Object.freeze({
  FULL: "full",
  REPLY: "reply",
});

export const ContentType = Object.freeze({
  HTML: "html",
  TEXT: "text",
});

// Mirrors _MAX_QUERY_CHARS in routes/mail.py.
export const MAX_QUERY_CHARS = 500;

export const HTTP_CONFLICT = 409; // No usable index.
