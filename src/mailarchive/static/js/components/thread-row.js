/* One conversation in the list. */

import { RoutePath } from "../constants.js";
import { h, icon } from "../dom.js";
import { fullDate, shortDate, shortNames } from "../format.js";
import { Route } from "../router.js";

export function threadRow(thread) {
  return h("a", { className: "thread-row", href: new Route(RoutePath.THREAD, thread.key) },
    h("span", { className: "thread-senders" },
      h("span", { className: "thread-names" },
        thread.senders.map(shortNames).join(", ") || "Unknown sender",
      ),
      thread.count > 1 ? h("span", { className: "thread-count" }, String(thread.count)) : null,
    ),
    h("span", { className: "thread-summary" },
      thread.has_attachment ? `${icon("attachment")} ` : null,
      h("span", { className: "thread-subject" }, thread.subject || "(no subject)"),
      h("span", { className: "thread-snippet" }, ` ${thread.snippet}`),
    ),
    h("time", { className: "thread-date", title: fullDate(thread.date) }, shortDate(thread.date)),
  );
}
