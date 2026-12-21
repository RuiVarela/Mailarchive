/* One email: header, and on demand its body and attachments. */

import { attachmentUrl, getText } from "../api.js";
import { BodyView, ContentType } from "../constants.js";
import { errorBox, h, icon } from "../dom.js";
import { fileSize, fullDate } from "../format.js";
import { mailFrame } from "./mail-frame.js";

const LINK = /(https?:\/\/[^\s<>"]+[^\s<>".,;:!?)\]'])/;
const IMAGE_TYPE = "image/";

// KeyboardEvent.key values that press a button.
const PRESS_KEYS = ["Enter", " "];

export const MessageState = Object.freeze({
  OPEN: "open",
  COLLAPSED: "collapsed",
});

export function messageCard(message, state, signal) {
  const details = h("span", { className: "message-details" });
  // Not a <button>: its text could not be selected.
  const header = h("div", {
    role: "button",
    tabindex: 0,
    className: "message-header",
    onClick: toggle,
    onKeydown: press,
  },
    h("span", { className: "message-sender" }, message.sender || "Unknown sender"),
    h("time", { className: "message-date" }, fullDate(message.date)),
    details,
  );
  const body = h("div", { hidden: true });
  const el = h("article", { className: "message" }, header, body);

  function toggle() {
    // A click that ends a text selection is not a toggle.
    if (!getSelection().isCollapsed) {
      return;
    }

    setOpen(body.hidden);
  }

  function press(event) {
    if (!PRESS_KEYS.includes(event.key)) {
      return;
    }

    event.preventDefault();  // Space would scroll the page.
    setOpen(body.hidden);
  }

  function setOpen(isOpen) {
    header.setAttribute("aria-expanded", String(isOpen));
    details.textContent = isOpen ? recipientLine(message) : message.preview;
    body.hidden = !isOpen;

    // Built once, when first visible: an iframe in a hidden box has no height.
    if (isOpen && !body.hasChildNodes()) {
      fill();
    }
  }

  function fill() {
    const content = h("div", {}, bodyContent(message.has_quote ? BodyView.REPLY : BodyView.FULL));
    body.append(content);

    // Reply first; the quoted original on demand.
    if (message.has_quote) {
      const showAll = h("button", { type: "button", className: "message-show-all", onClick: () => {
        content.replaceChildren(bodyContent(BodyView.FULL));
        showAll.remove();
      } }, "Show complete message");
      body.append(showAll);
    }

    const files = attachmentLinks(message);
    if (files.length) {
      body.append(h("div", { className: "attachments" }, files));
    }
  }

  function bodyContent(view) {
    if (message.content_type === ContentType.HTML) {
      return mailFrame(message.key, view, signal);
    }

    const el = h("div", { className: "message-text" });
    loadText(el, view);
    return el;
  }

  // Not in the thread: a long thread would repeat its history in every email.
  async function loadText(el, view) {
    try {
      el.replaceChildren(...linkify(await getText(message.key, view, signal)));
    } catch (error) {
      if (signal.aborted) {
        return;
      }
      el.replaceChildren(errorBox(error.message, () => loadText(el, view)));
    }
  }

  setOpen(state === MessageState.OPEN);
  return el;
}

// "To: bob@x.com · Cc: eve@x.com · Inbox, Work"
function recipientLine(message) {
  const people = [["To", message.to], ["Cc", message.cc], ["Bcc", message.bcc]]
    .filter(([, value]) => value)
    .map(([name, value]) => `${name}: ${value}`);
  return [...people, message.labels.join(", ")].filter(Boolean).join(" · ");
}

function attachmentLinks(message) {
  return message.attachments
    // Number before filtering: it is the attachment's address.
    .map((item, number) => ({ ...item, number }))
    .filter((item) => !item.is_inline || !item.content_type.startsWith(IMAGE_TYPE))
    .map((item) =>
      h("a", {
        className: "attachment",
        href: attachmentUrl(message.key, item.number),
        download: "",
      }, `${icon("attachment")} ${item.name} (${fileSize(item.size)})`),
    );
}

// split() with a group keeps the links, at odd positions.
function linkify(text) {
  return text.split(LINK).map((part, index) =>
    index % 2
      ? h("a", { href: part, target: "_blank", rel: "noopener noreferrer" }, part)
      : part,
  );
}
