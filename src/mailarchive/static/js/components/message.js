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

// Body shut, header as closed, until the content arrives: no half-built email.
const LOADING_CLASS = "message-loading";

// Complete message, laid out but hidden while it loads under the reply.
const PENDING_CLASS = "message-pending";

export const MessageState = Object.freeze({
  OPEN: "open",
  COLLAPSED: "collapsed",
});

// onReady: called when the body is first shown.
export function messageCard(message, state, signal, onReady = () => {}) {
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
  const body = h("div", { className: "message-body", hidden: true });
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
    body.hidden = !isOpen;

    // Built once, when first visible: an iframe in a hidden box has no height.
    if (isOpen && !body.hasChildNodes()) {
      fill();
    }

    // Header keeps its size while loading. e.g. a long To line wraps.
    if (isOpen && el.classList.contains(LOADING_CLASS)) {
      return;
    }

    showHeader(isOpen);
  }

  function showHeader(isOpen) {
    header.setAttribute("aria-expanded", String(isOpen));
    details.textContent = isOpen ? recipientLine(message) : message.preview;
  }

  // Closed meanwhile: header stays closed.
  function reveal() {
    el.classList.remove(LOADING_CLASS);
    onReady();
    if (!body.hidden) {
      showHeader(true);
    }
  }

  function fill() {
    el.classList.add(LOADING_CLASS);
    const content = h("div", {}, bodyContent(message.has_quote ? BodyView.REPLY : BodyView.FULL, reveal));
    body.append(content);

    // Reply first; the quoted original on demand.
    if (message.has_quote) {
      const showAll = h("button", { type: "button", className: "message-show-all", onClick: () => {
        showFull(content, showAll);
      } }, "Show complete message");
      body.append(showAll);
    }

    const files = attachmentLinks(message);
    if (files.length) {
      body.append(h("div", { className: "attachments" }, files));
    }
  }

  // Reply stays until the complete message is ready, then both swap at once.
  // Not moved: a moved iframe reloads.
  function showFull(content, showAll) {
    showAll.disabled = true;
    const reply = content.firstChild;
    const full = h("div", { className: PENDING_CLASS });
    full.append(bodyContent(BodyView.FULL, () => {
      reply.remove();
      full.classList.remove(PENDING_CLASS);
      showAll.remove();
    }));
    content.append(full);
  }

  // onReady: called once the content is shown, text or error.
  function bodyContent(view, onReady) {
    if (message.content_type === ContentType.HTML) {
      return mailFrame(message.key, view, signal, onReady);
    }

    const el = h("div", { className: "message-text" });
    loadText(el, view, onReady);
    return el;
  }

  // Not in the thread: a long thread would repeat its history in every email.
  async function loadText(el, view, onReady) {
    try {
      el.replaceChildren(...linkify(await getText(message.key, view, signal)));
    } catch (error) {
      if (signal.aborted) {
        return;
      }
      el.replaceChildren(errorBox(error.message, () => loadText(el, view, onReady)));
    }
    onReady();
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
