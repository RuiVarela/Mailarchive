/* Status banner: ingestion progress, error or notice.

   Returns { el, showProgress(status), showError(msg, warnings, onRetry),
             showNotice(msg, warnings, action, onAction), hide() }.
*/

import { IngestPhase, IngestStatus } from "../constants.js";
import { h } from "../dom.js";
import { timeLeft } from "../format.js";

const BannerKind = Object.freeze({
  PROGRESS: "progress",
  ERROR: "error",
  NOTICE: "notice",
});

const PERCENT = 100;

export function statusBanner() {
  const el = h("div", { className: "status-banner", role: "status", hidden: true });

  function show(kind, ...children) {
    el.dataset.kind = kind;
    el.replaceChildren(...children.filter(Boolean));
    el.hidden = false;
  }

  return {
    el,

    showProgress(status) {
      show(BannerKind.PROGRESS, h("span", {}, progressText(status)), progressBar(status));
    },

    showError(message, warnings, onRetry) {
      show(BannerKind.ERROR, h("span", {}, message), button("Retry", onRetry), list(warnings));
    },

    showNotice(message, warnings, action, onAction) {
      show(BannerKind.NOTICE, h("span", {}, message), button(action, onAction), list(warnings));
    },

    hide() {
      el.hidden = true;
    },
  };
}

// "Reading mail… 38%, 14,389 emails, 2 min left"
function progressText(status) {
  if (status.status === IngestStatus.QUEUED) return "Waiting for another import…";
  if (status.phase === IngestPhase.FINALIZING) return "Finishing…";
  if (!status.total_bytes) return "Starting…";

  return [
    `Reading mail… ${Math.floor((PERCENT * status.done_bytes) / status.total_bytes)}%`,
    `${status.messages.toLocaleString()} emails`,
    timeLeft(status.eta_seconds),
  ].filter(Boolean).join(", ");
}

// Without a value the browser shows an "in progress" animation.
function progressBar(status) {
  const isReading = status.phase === IngestPhase.READING && status.total_bytes;
  return h("progress", {
    max: status.total_bytes || 1,
    value: isReading ? status.done_bytes : null,
    "aria-label": "Import progress",
  });
}

function button(text, onClick) {
  return h("button", { type: "button", onClick }, text);
}

function list(warnings) {
  if (!warnings.length) return null;
  return h("ul", { className: "status-warnings" }, warnings.map((text) => h("li", {}, text)));
}
