/* Full page while there is no index to show. */

import { getMe } from "../api.js";
import { statusBanner } from "../components/status-banner.js";
import { clear, h } from "../dom.js";
import { follow, start } from "../ingest.js";

const NO_INDEX = "There is no index yet.";

export async function renderProgress(app, { signal, reload }) {
  const banner = statusBanner();

  clear(app);
  app.append(
    h("main", { className: "section" },
      h("div", { className: "progress-page" },
        h("h1", { className: "page-title" }, "Importing your mail"),
        banner.el,
      ),
    ),
  );

  async function watch() {
    // Starts the first ingestion.
    await getMe(signal);
    const { status } = await follow(banner.showProgress, signal);
    const me = await getMe(signal);

    if (me.has_index) {
      reload();
      return;
    }
    banner.showError(status.error ?? NO_INDEX, status.warnings, () => attempt(retry));
  }

  async function retry() {
    await start();
    await watch();
  }

  async function attempt(action) {
    try {
      await action();
    } catch (error) {
      if (!signal.aborted) banner.showError(error.message, [], () => attempt(watch));
    }
  }

  await attempt(watch);
}
