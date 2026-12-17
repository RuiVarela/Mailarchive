/* Sidebar: user name, Gmail's sections, then the user's labels. */

import { LabelKind, RoutePath } from "../constants.js";
import { h } from "../dom.js";
import { Route } from "../router.js";

export function labelList({ user, labels, current }) {
  const link = (route, name, count = null) =>
    h("a", {
      className: "label-link",
      href: route,
      "aria-current": route.toString() === current.toString() ? "page" : null,
    },
      h("span", {}, name),
      count === null ? null : h("span", { className: "label-count" }, count.toLocaleString()),
    );

  const links = (kind) =>
    labels
      .filter((label) => label.kind === kind)
      .map(({ name, count }) => link(new Route(RoutePath.LABEL, name), name, count));

  const own = links(LabelKind.USER);

  return h("nav", { className: "labels", "aria-label": "Labels" },
    h("div", { className: "labels-user" }, user),
    link(new Route(RoutePath.ALL), "All mail"),
    links(LabelKind.SYSTEM),
    own.length ? h("h2", { className: "labels-title" }, "Labels") : null,
    own,
  );
}
