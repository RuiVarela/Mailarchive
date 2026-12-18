/* Ingestion state above the list. The old index stays readable meanwhile.

   new files ─► "Update" ─► progress ─► reload
                               └─ error ─► "Retry"

   Returns { el, run() }: run starts an ingestion, e.g. a reindex.
*/

import { IngestStatus } from "../constants.js";
import { follow, start } from "../ingest.js";
import { statusBanner } from "./status-banner.js";

// Warnings last as long as the server: remember the dismissed ones.
const DISMISSED_KEY = "dismissed-warnings";

export function ingestBanner({ me, signal, reload }) {
  const banner = statusBanner();

  async function run() {
    try {
      await start();
    } catch (error) {
      banner.showError(error.message, [], run);
      return;
    }
    await watch();
  }

  async function watch() {
    try {
      const { status, isNew } = await follow(banner.showProgress, signal);
      if (signal.aborted) return;

      if (isNew) {
        reload();
        return;
      }
      showResult(status);
    } catch (error) {
      if (!signal.aborted) banner.showError(error.message, [], watch);
    }
  }

  function showResult(status) {
    const text = status.warnings.join("\n");

    if (status.status === IngestStatus.FAILED) {
      banner.showError(status.error, status.warnings, run);
    } else if (me.source_changed) {
      banner.showNotice("Your mail files have changed.", [], "Update", run);
    } else if (text && localStorage.getItem(DISMISSED_KEY) !== text) {
      banner.showNotice("Some files had problems.", status.warnings, "Dismiss", () => {
        localStorage.setItem(DISMISSED_KEY, text);
        banner.hide();
      });
    } else {
      banner.hide();
    }
  }

  watch();
  return { el: banner.el, run };
}
