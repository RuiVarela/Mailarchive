/* Search input component: field with search icon. */

import { h, icon } from "../dom.js";

// onChange fires on every keystroke. title: optional tooltip (e.g. accepted formats).
// value: initial text (restored query).
export function searchInput({ placeholder = "Search", title, value = "", onChange }) {
  const input = h("input", {
    type: "text",
    className: "search-input-field",
    placeholder,
    "aria-label": "Search",
    value,
  });

  const clearBtn = h("button", {
    type: "button",
    className: "search-input-clear",
    "aria-label": "Clear search",
    hidden: !value,
  }, icon("close"));

  const container = h("div", { className: "search-input", title },
    icon("search"),
    input,
    clearBtn,
  );

  // Cross only while there is text to clear.
  input.addEventListener("input", () => {
    clearBtn.hidden = !input.value;
    onChange(input.value);
  });

  clearBtn.addEventListener("click", () => {
    input.value = "";
    clearBtn.hidden = true;
    onChange("");
    input.focus();
  });

  // Show another text without searching.
  function setText(text) {
    input.value = text;
    clearBtn.hidden = !text;
  }

  return { el: container, input, setText };
}
