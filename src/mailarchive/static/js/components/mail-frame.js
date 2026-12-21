/* Email HTML in a sandboxed iframe, as tall as its content.

   Scripts never run: no allow-scripts here, nor in the server's CSP.
*/

import { htmlUrl } from "../api.js";
import { h } from "../dom.js";

// allow-same-origin: lets us measure. Keep equal to _CSP in routes/mail.py.
const SANDBOX = "allow-same-origin allow-popups allow-popups-to-escape-sandbox";

// Until "load", which waits for slow remote images.
const MEASURE_MS = 200;

const SCROLLBAR_PX = 16;

// view: HtmlView.
export function mailFrame(messageKey, view, signal) {
  const frame = h("iframe", {
    className: "message-frame",
    sandbox: SANDBOX,
    title: "Email content",
    src: htmlUrl(messageKey, view),
  });
  const el = h("div", {}, frame);

  const timer = setInterval(() => fit(frame), MEASURE_MS);
  frame.addEventListener("load", () => {
    clearInterval(timer);
    fit(frame);
  });

  // Width changes reflow the email.
  const observer = new ResizeObserver(() => fit(frame));
  observer.observe(el);

  signal.addEventListener("abort", () => {
    clearInterval(timer);
    observer.disconnect();
  }, { once: true });

  return el;
}

function fit(frame) {
  const root = frame.contentDocument?.documentElement;
  const parent = frame.parentElement;
  if (!root || !parent) return;

  // Frame is as tall as the email: the page scrolls, never the email.
  // e.g. body { height: 100% } plus margins outgrows any frame height.
  root.style.overflowY = "hidden";

  // Measure from 0, or the height could only grow. Parent keeps its size
  // meanwhile, or the page would scroll.
  parent.style.minHeight = `${parent.offsetHeight}px`;
  frame.style.height = "0";

  const scrollbar = root.scrollWidth > root.clientWidth ? SCROLLBAR_PX : 0;
  frame.style.height = `${root.scrollHeight + scrollbar}px`;
  parent.style.minHeight = "";
}
