/* "?" button and the panel it opens: active user, how to search, and reindex.

   Native popover: Escape or a click outside closes it.
*/

import { h, icon } from "../dom.js";

const PANEL_ID = "search-help";

// Mirrors services/search.py.
const EXAMPLES = [
  ["annual report", "Both words, anywhere in the email"],
  ['"annual report"', "The exact phrase"],
  ["inv*", "Words starting with “inv”"],
  ["from:ana", "Sender: part of a name or address"],
  ["to:bob@x.com", "Recipient, including Cc and Bcc"],
  ["subject:invoice", "Word in the subject"],
  ['label:"My label"', "Full label name"],
  ["after:2024-01-31", "That day or later"],
  ["before:2024-12-31", "Earlier than that day"],
  ["has:attachment", "With an attachment"],
];

const NOTES = [
  "Combine them: from:ana subject:invoice after:2024-01-01. One email must match everything.",
  'Use quotes for values with spaces: from:"Ana Silva".',
  "Words match whole: “inv” does not find “invoice”, “inv*” does.",
  "Case and accents are ignored: “ferias” finds “Férias”.",
];

// user: active user's name. onReindex: rebuilds the index from the mail files.
export function searchHelp({ user, onReindex }) {
  const button = h("button", {
    type: "button",
    className: "search-help-button",
    popovertarget: PANEL_ID,
    "aria-label": "Search help",
  }, icon("help"));

  const panel = h("div", {
    id: PANEL_ID,
    className: "search-help",
    popover: "auto",
    role: "dialog",
    "aria-label": "Search help",
  },
    h("p", { className: "search-help-user" }, "Signed in as ", h("strong", {}, user)),
    h("h2", { className: "search-help-title" }, "How to search"),
    h("dl", { className: "search-help-examples" }, EXAMPLES.map(([query, meaning]) => [
      h("dt", {}, h("code", {}, query)),
      h("dd", {}, meaning),
    ])),
    h("ul", { className: "search-help-notes" }, NOTES.map((note) => h("li", {}, note))),
    h("div", { className: "search-help-actions" },
      h("button", {
        type: "button", popovertarget: PANEL_ID, popovertargetaction: "hide",
      }, "Close"),
      h("button", { type: "button", className: "search-help-reindex", onClick: reindex }, "Reindex"),
    ),
  );

  // Close first: progress shows in the banner.
  function reindex() {
    panel.hidePopover();
    onReindex();
  }

  return [button, panel];
}
