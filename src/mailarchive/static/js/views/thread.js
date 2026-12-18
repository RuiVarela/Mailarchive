/* One conversation, oldest email first. Only the last one starts open.

   Rendered into the center pane of the list view; throws on API errors.
*/

import { getThread } from "../api.js";
import { messageCard, MessageState } from "../components/message.js";
import { h, icon } from "../dom.js";

export async function renderThread(container, key, { signal, backTo }) {
  const thread = await getThread(key, signal);
  if (signal.aborted) return;

  const last = thread.messages.length - 1;
  const list = h("div", { className: "messages" });

  container.append(
    h("header", { className: "thread-header" },
      h("a", { className: "thread-back", href: backTo, "aria-label": "Back" }, icon("back")),
      h("h1", { className: "thread-title" }, thread.subject || "(no subject)"),
    ),
    list,
  );

  // Already in the page: emails need their width to get a height.
  list.append(...thread.messages.map((message, index) =>
    messageCard(message, index === last ? MessageState.OPEN : MessageState.COLLAPSED, signal),
  ));
}
