/* Bootstrap: route changes → view render.

   hashchange ─► router ─► render(route)
                             ├─ save scroll of previous route
                             ├─ abort previous view (polls, requests)
                             ├─ view(app, route, { signal, reload, backTo })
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
let current = null;
let lastList = new Route(RoutePath.ALL);

async function render(route) {
  if (current) {
    saveScroll(current, app);
  }
  current = route;

  if (route.path !== RoutePath.THREAD) {
    lastList = route;
  }

  controller?.abort();
  controller = new AbortController();
  const { signal } = controller;
  const context = { signal, reload: () => render(route), backTo: lastList };

  clear(app);

  try {
    await show(route, context);
  } catch (error) {
    // Aborted: another view owns the page now.
    if (signal.aborted) return;

    clear(app);
    app.append(errorBox(error.message, context.reload));
    return;
  }

  if (!signal.aborted) {
    restoreScroll(route, app);
  }
}

async function show(route, context) {
  try {
    await VIEWS[route.path](app, route, context);
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== HTTP_CONFLICT) throw error;
    await renderProgress(app, context);
  }
}

subscribe(render);
render(Route.parse());
