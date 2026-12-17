/* One conversation, oldest email first. Only the last one starts open. */

import { getThread } from "../api.js";
import { messageCard, MessageState } from "../components/message.js";
import { h, icon } from "../dom.js";

export async function renderThread(app, route, { signal, backTo }) {
  const thread = await getThread(route.id, signal);
  if (signal.aborted) return;

  const last = thread.messages.length - 1;
  const list = h("div", { className: "messages" });

  app.append(
    h("header", { className: "toolbar" },
      h("a", { className: "toolbar-back", href: backTo, "aria-label": "Back" }, icon("back")),
      h("h1", { className: "toolbar-title" }, thread.subject || "(no subject)"),
    ),
    h("main", { className: "section" }, list),
  );

  // Already in the page: emails need their width to get a height.
  list.append(...thread.messages.map((message, index) =>
    messageCard(message, index === last ? MessageState.OPEN : MessageState.COLLAPSED, signal),
  ));
}
