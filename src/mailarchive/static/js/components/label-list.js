/* Sidebar: Gmail's sections, then the user's labels.

   Returns { el, select(route), restoreScroll() }.
*/

import { LabelKind, RoutePath } from "../constants.js";
import { h } from "../dom.js";
import { Route } from "../router.js";

// Kept while a conversation is open.
let scrollTop = 0;

export function labelList(labels) {
  const link = (route, name, count = null) =>
    h("a", {
      className: "label-link",
      href: route,
    },
      h("span", {}, name),
      count === null ? null : h("span", { className: "label-count" }, count.toLocaleString()),
    );

  const links = (kind) =>
    labels
      .filter((label) => label.kind === kind)
      .map(({ name, count }) => link(new Route(RoutePath.LABEL, name), name, count));

  const own = links(LabelKind.USER);

  const el = h("nav", { className: "labels", "aria-label": "Labels" },
    link(new Route(RoutePath.ALL), "All mail"),
    links(LabelKind.SYSTEM),
    own.length ? h("h2", { className: "labels-title" }, "Labels") : null,
    own,
  );

  el.addEventListener("scroll", () => {
    scrollTop = el.scrollTop;
  });

  return {
    el,

    select(route) {
      for (const item of el.querySelectorAll(".label-link")) {
        if (item.getAttribute("href") === route.toString()) {
          item.setAttribute("aria-current", "page");
        } else {
          item.removeAttribute("aria-current");
        }
      }
    },

    // Once in the page: before, there is nothing to scroll.
    restoreScroll() {
      el.scrollTop = scrollTop;
    },
  };
}
