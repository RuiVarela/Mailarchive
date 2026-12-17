/* DOM helpers. Mail content is hostile: text only, never innerHTML. */

export function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);

  for (const [key, value] of Object.entries(props)) {
    if (key === "className") {
      el.className = value;
    } else if (key.startsWith("on")) {
      el.addEventListener(key.slice(2).toLowerCase(), value);
    } else if (value !== false && value !== null && value !== undefined) {
      el.setAttribute(key, String(value));
    }
  }

  // append() turns strings into text nodes.
  el.append(...children.flat(Infinity).filter((child) => child != null));
  return el;
}

export function clear(parent) {
  parent.replaceChildren();
}

export function icon(name) {
  const icons = {
    attachment: "📎",
    back: "❮",
    close: "✕",
    help: "?",
    menu: "☰",
    search: "🔍",
  };
  return icons[name] || "?";
}

export function errorBox(message, onRetry) {
  return h("div", { className: "error-inline", role: "alert" },
    h("div", {}, message),
    h("button", { type: "button", onClick: onRetry }, "Retry"),
  );
}
