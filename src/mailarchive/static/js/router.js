/* Hash-based router. */

import { RoutePath } from "./constants.js";

export class Route {
  // id: label name or thread key.
  constructor(path, id = null) {
    this.path = path;
    this.id = id;
  }

  // "#/l/Work%2F2024" → LABEL, "Work/2024"
  static parse() {
    const [path, id] = location.hash.replace(/^#\/?/, "").split("/");

    if (!id || ![RoutePath.LABEL, RoutePath.THREAD].includes(path)) {
      return new Route(RoutePath.ALL);
    }

    try {
      return new Route(path, decodeURIComponent(id));
    } catch {
      // Malformed "%", e.g. typed by hand.
      return new Route(RoutePath.ALL);
    }
  }

  toString() {
    return this.path === RoutePath.ALL ? "#/" : `#/${this.path}/${encodeURIComponent(this.id)}`;
  }
}

export function subscribe(fn) {
  window.addEventListener("hashchange", () => fn(Route.parse()));
}
