/* Bootstrap: route changes → view render.

   hashchange ─► router ─► render(route)
                             ├─ save scroll of previous route
                             ├─ list to list ─► view.show(route), page stays
                             ├─ abort previous view (polls, requests)
                             ├─ else: view(app, route, { signal, reload, backTo })
                             │     └─ no index ─► progress view ─► render again
                             └─ view content ready → restore scroll
*/

import { ApiError } from "./api.js";
import { HTTP_CONFLICT, RoutePath } from "./constants.js";
import { clear, errorBox } from "./dom.js";
import { Route, subscribe } from "./router.js";
import { restoreScroll, saveScroll } from "./scroll.js";
import { renderProgress } from "./views/progress.js";
import { renderThread } from "./views/thread.js";
import { renderThreads } from "./views/threads.js";

const app = document.getElementById("app");

const VIEWS = Object.freeze({
  [RoutePath.ALL]: renderThreads,
  [RoutePath.LABEL]: renderThreads,
  [RoutePath.THREAD]: renderThread,
});

let controller = null;
let current = null; // Route asked for.
let shown = null; // Route whose content is in the page.
let listView = null; // Set while a list is in the page.
let lastList = new Route(RoutePath.ALL);

async function render(route) {
  if (shown) {
    saveScroll(shown, app);
  }
  shown = null;
  current = route;

  if (route.path !== RoutePath.THREAD) {
    lastList = route;

    if (listView) {
      await listView.show(route);
      finish(route);
      return;
    }
  }

  controller?.abort();
  controller = new AbortController();
  const { signal } = controller;
  const context = { signal, reload, backTo: lastList };

  listView = null;
  clear(app);

  try {
    const view = await show(route, context);
    if (signal.aborted) return;

    listView = view ?? null;
    finish(route);
  } catch (error) {
    // Aborted: another view owns the page now.
    if (signal.aborted) return;

    clear(app);
    app.append(errorBox(error.message, reload));
  }
}

function finish(route) {
  // Another route was asked for meanwhile.
  if (route !== current) return;

  shown = route;
  restoreScroll(route, app);
}

// Everything again, e.g. after an import.
function reload() {
  listView = null;
  return render(current);
}

// Returns what the view returns: { show } for lists.
async function show(route, context) {
  try {
    return await VIEWS[route.path](app, route, context);
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== HTTP_CONFLICT) throw error;
    await renderProgress(app, context);
    return null;
  }
}

subscribe(render);
render(Route.parse());
