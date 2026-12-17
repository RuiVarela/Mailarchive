/* One email: header, and on demand its body and attachments. */

import { attachmentUrl } from "../api.js";
import { h, icon } from "../dom.js";
import { fileSize, fullDate } from "../format.js";
import { mailFrame } from "./mail-frame.js";

const PREVIEW_CHARS = 200;

const LINK = /(https?:\/\/[^\s<>"]+[^\s<>".,;:!?)\]'])/;
const IMAGE_TYPE = "image/";

export const MessageState = Object.freeze({
  OPEN: "open",
  COLLAPSED: "collapsed",
});

export function messageCard(message, state, signal) {
  const details = h("span", { className: "message-details" });
  const header = h("button", { type: "button", className: "message-header", onClick: toggle },
    h("span", { className: "message-sender" }, message.sender || "Unknown sender"),
    h("time", { className: "message-date" }, fullDate(message.date)),
    details,
  );
  const body = h("div", { hidden: true });
  const el = h("article", { className: "message" }, header, body);

  function toggle() {
    setOpen(body.hidden);
  }

  function setOpen(isOpen) {
    header.setAttribute("aria-expanded", String(isOpen));
    details.textContent = isOpen ? recipientLine(message) : message.text.slice(0, PREVIEW_CHARS);
    body.hidden = !isOpen;

    // Built once, when first visible: an iframe in a hidden box has no height.
    if (isOpen && !body.hasChildNodes()) {
      fill();
    }
  }

  function fill() {
    body.append(
      message.has_html
        ? mailFrame(message.key, signal)
        : h("div", { className: "message-text" }, linkify(message.text)),
    );

    const files = attachmentLinks(message);
    if (files.length) {
      body.append(h("div", { className: "attachments" }, files));
    }
  }

  setOpen(state === MessageState.OPEN);
  return el;
}

// "To: bob@x.com · Inbox, Work"
function recipientLine(message) {
  const to = message.recipients ? `To: ${message.recipients}` : "";
  return [to, message.labels.join(", ")].filter(Boolean).join(" · ");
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
