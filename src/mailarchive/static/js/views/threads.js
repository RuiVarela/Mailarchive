/* Conversations: labels, search, infinite list.

   ┌────────────────────────────┐
   │ toolbar: ☰ search ?        │
   ├────────────────────────────┤
   │ ingestion banner           │
   ├────────┬───────────────────┤
   │ labels │ rows…             │
   │        │ end ─► visible: next page
   └────────┴───────────────────┘
*/

import { getMe, listLabels, listThreads } from "../api.js";
import { ingestBanner } from "../components/ingest-banner.js";
import { labelList } from "../components/label-list.js";
import { searchHelp } from "../components/search-help.js";
import { searchInput } from "../components/search-input.js";
import { threadRow } from "../components/thread-row.js";
import { MAX_QUERY_CHARS, RoutePath } from "../constants.js";
import { clear, errorBox, h, icon } from "../dom.js";
import { getList, saveList } from "../list-store.js";

const SEARCH_DELAY_MS = 250;

// Load the next page before the end is visible.
const PRELOAD_MARGIN = "600px";

const LabelsState = Object.freeze({ OPEN: "open", CLOSED: "closed" });

export async function renderThreads(app, route, { signal, reload }) {
  const label = route.path === RoutePath.LABEL ? route.id : null;
  const saved = getList(route);

  const [me, labels, firstPage] = await Promise.all([
    getMe(signal),
    listLabels(signal),
    saved.threads ? null : listThreads({ query: saved.query, label }, signal),
  ]);
  if (signal.aborted) return;

  const rows = h("div", {});
  const end = h("div", { className: "list-end" });
  const section = h("main", { className: "section" }, rows, end);
  const layout = h("div", { className: "mail-layout" },
    labelList({ user: me.user, labels, current: route }),
    section,
  );

  const search = searchInput({
    placeholder: label ? `Search ${label}` : "Search mail",
    value: saved.query,
    onChange: scheduleSearch,
  });
  search.input.maxLength = MAX_QUERY_CHARS;

  app.append(
    h("header", { className: "toolbar" },
      h("button", {
        type: "button", className: "labels-toggle", "aria-label": "Labels", onClick: toggleLabels,
      }, icon("menu")),
      search.el,
      searchHelp(),
    ),
    ingestBanner({ me, signal, reload }),
    layout,
  );

  let list = saved;
  let timer = null;
  let isLoading = false;
  let requests = new AbortController(); // For the current search only.
  signal.addEventListener("abort", () => {
    clearTimeout(timer);
    requests.abort();
    observer.disconnect();
  }, { once: true });

  const observer = new IntersectionObserver(
    (entries) => {
      if (entries.at(-1).isIntersecting) loadMore();
    },
    { root: section, rootMargin: PRELOAD_MARGIN },
  );

  if (firstPage) {
    list = { query: saved.query, threads: [], cursor: null };
    addPage(firstPage);
  } else {
    showRows(list.threads);
  }

  function toggleLabels() {
    const isOpen = layout.dataset.labels === LabelsState.OPEN;
    layout.dataset.labels = isOpen ? LabelsState.CLOSED : LabelsState.OPEN;
  }

  function scheduleSearch(query) {
    clearTimeout(timer);
    timer = setTimeout(() => runSearch(query), SEARCH_DELAY_MS);
  }

  async function runSearch(query) {
    // Late answers to the previous search must not show up.
    requests.abort();
    requests = new AbortController();
    const { signal: current } = requests;
    isLoading = false;

    try {
      const page = await listThreads({ query, label }, current);
      if (current.aborted) return;

      clear(rows);
      section.scrollTop = 0;
      list = { query, threads: [], cursor: null };
      addPage(page);
    } catch (error) {
      if (current.aborted) return;

      // The old rows would pass for results.
      clear(rows);
      list = { query, threads: [], cursor: null };
      showError(error, () => runSearch(query));
    }
  }

  async function loadMore() {
    if (isLoading || !list.cursor) return;

    isLoading = true;
    const { signal: current } = requests;

    try {
      const page = await listThreads({ query: list.query, label, cursor: list.cursor }, current);
      if (current.aborted) return;

      isLoading = false;
      addPage(page);
    } catch (error) {
      if (current.aborted) return;

      isLoading = false;
      showError(error, loadMore);
    }
  }

  function addPage(page) {
    list = {
      query: list.query,
      threads: [...list.threads, ...page.threads],
      cursor: page.next_cursor,
    };
    saveList(route, list);
    showRows(page.threads);
  }

  function showRows(threads) {
    rows.append(...threads.map(threadRow));
    clear(end);

    if (!list.threads.length) {
      end.append(h("div", { className: "empty-state" }, "No conversations found."));
    }

    // Observing again reports at once: fills tall screens page by page.
    observer.unobserve(end);
    if (list.cursor) {
      observer.observe(end);
    }
  }

  function showError(error, onRetry) {
    end.replaceChildren(errorBox(error.message, onRetry));
  }
}
