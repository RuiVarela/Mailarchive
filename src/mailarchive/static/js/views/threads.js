/* Conversations: labels, search, infinite list or one conversation.

   ┌────────────────────────────┐
   │ toolbar: ☰ search ?        │
   ├────────────────────────────┤
   │ ingestion banner           │
   ├────────┬───────────────────┤
   │ labels │ rows…  or  thread │
   │        │ end ─► visible: next page
   └────────┴───────────────────┘

   Returns { show(route) }: another label or a conversation changes the center, not the page.
*/

import { getMe, listLabels, listThreads } from "../api.js";
import { ingestBanner } from "../components/ingest-banner.js";
import { labelList } from "../components/label-list.js";
import { searchHelp } from "../components/search-help.js";
import { searchInput } from "../components/search-input.js";
import { threadRow } from "../components/thread-row.js";
import { renderThread } from "./thread.js";
import { HTTP_CONFLICT, MAX_QUERY_CHARS, RoutePath } from "../constants.js";
import { clear, errorBox, h, icon } from "../dom.js";
import { getList, saveList } from "../list-store.js";

const SEARCH_DELAY_MS = 250;

// Load the next page before the end is visible.
const PRELOAD_MARGIN = "600px";

const LabelsState = Object.freeze({ OPEN: "open", CLOSED: "closed" });

// Next conversation, built under the current view until ready.
const PENDING_CLASS = "reader-pending";

export async function renderThreads(app, firstRoute, { signal, reload, backTo }) {
  // The list's route; a conversation opened first keeps the list it came from.
  const isThread = firstRoute.path === RoutePath.THREAD;
  let route = isThread ? backTo : firstRoute;
  let label = labelOf(route);
  const saved = getList(route);

  const [me, labels, firstPage] = await Promise.all([
    getMe(signal),
    listLabels(signal),
    saved.threads ? null : listThreads({ query: saved.query, label }, signal),
  ]);
  if (signal.aborted) return;

  const sidebar = labelList(labels);
  const rows = h("div", {});
  const end = h("div", { className: "list-end" });
  const listPane = h("div", { hidden: isThread }, rows, end);
  let reader = h("div", { hidden: true });
  const section = h("main", { className: "section" }, listPane, reader);
  const layout = h("div", { className: "mail-layout" }, sidebar.el, section);

  const search = searchInput({ onChange: scheduleSearch });
  const ingest = ingestBanner({ me, signal, reload });
  search.input.maxLength = MAX_QUERY_CHARS;

  app.append(
    h("header", { className: "toolbar" },
      h("button", {
        type: "button", className: "labels-toggle", "aria-label": "Labels", onClick: toggleLabels,
      }, icon("menu")),
      search.el,
      searchHelp({ user: me.user, onReindex: ingest.run }),
    ),
    ingest.el,
    layout,
  );
  sidebar.restoreScroll();
  showRoute(saved.query);

  let list = saved;
  let timer = null;
  let isLoading = false;
  let requests = new AbortController(); // For the current search only.
  let reading = new AbortController(); // For the open conversation only.
  signal.addEventListener("abort", () => {
    clearTimeout(timer);
    requests.abort();
    reading.abort();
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

  if (isThread) {
    await openThread(firstRoute);
  }

  return { show };

  async function show(next) {
    clearTimeout(timer);
    layout.dataset.labels = LabelsState.CLOSED;

    if (next.path === RoutePath.THREAD) {
      await openThread(next);
      return;
    }

    route = next;
    label = labelOf(route);

    const known = getList(route);
    showRoute(known.query);

    if (!known.threads) {
      // An open thread stays until the new rows arrive: the old ones would flash.
      const shown = reading;
      await runSearch(known.query);

      // Another thread or list asked for meanwhile: that one decides.
      if (reading === shown && route === next) {
        closeThread();
      }
      return;
    }

    closeThread();
    startRequests();
    list = known;
    clear(rows);
    section.scrollTop = 0;
    showRows(list.threads);
  }

  // Everything around the rows.
  function showRoute(query) {
    sidebar.select(route);
    search.setText(query);
    search.input.placeholder = label ? `Search ${label}` : "Search mail";
  }

  // Late answers for the previous list must not show up.
  function startRequests() {
    requests.abort();
    requests = new AbortController();
    isLoading = false;
    return requests.signal;
  }

  // Replaces the rows; the list stays loaded for "back".
  // Rows or the previous thread stay until the new one is ready: no flicker.
  async function openThread(thread) {
    reading.abort();
    reading = new AbortController();
    const current = reading.signal;

    const next = h("div", { className: PENDING_CLASS });
    section.append(next);

    try {
      await renderThread(next, thread.id, { signal: current, backTo: route });
    } catch (error) {
      if (!current.aborted && error.status === HTTP_CONFLICT) {
        reload();
        return;
      }
      if (!current.aborted) {
        next.replaceChildren(errorBox(error.message, () => openThread(thread)));
      }
    }

    if (current.aborted) {
      next.remove();
      return;
    }

    // Swapped, not moved: a moved iframe reloads.
    reader.remove();
    reader = next;
    reader.classList.remove(PENDING_CLASS);
    listPane.hidden = true;
    section.scrollTop = 0;
  }

  function closeThread() {
    reading.abort();
    clear(reader);
    reader.hidden = true;
    listPane.hidden = false;
  }

  function toggleLabels() {
    const isOpen = layout.dataset.labels === LabelsState.OPEN;
    layout.dataset.labels = isOpen ? LabelsState.CLOSED : LabelsState.OPEN;
  }

  function scheduleSearch(query) {
    clearTimeout(timer);
    timer = setTimeout(() => searchTyped(query), SEARCH_DELAY_MS);
  }

  function searchTyped(query) {
    // Reading: search in the list it came from, e.g. Gmail.
    if (!reader.hidden) {
      saveList(route, { query, threads: null, cursor: null });
      location.hash = route;
      return;
    }

    runSearch(query);
  }

  async function runSearch(query) {
    const current = startRequests();

    // The old rows stay meanwhile: do not load more of them.
    isLoading = true;

    try {
      const page = await listThreads({ query, label }, current);
      if (current.aborted) return;

      isLoading = false;
      clear(rows);
      section.scrollTop = 0;
      list = { query, threads: [], cursor: null };
      addPage(page);
    } catch (error) {
      if (current.aborted) return;

      isLoading = false;
      if (error.status === HTTP_CONFLICT) {
        reload();
        return;
      }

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

function labelOf(route) {
  return route.path === RoutePath.LABEL ? route.id : null;
}
