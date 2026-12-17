/* Values to display text. */

const SIZE_UNITS = ["B", "KB", "MB", "GB"];
const SIZE_STEP = 1024;

const SECONDS_PER_MINUTE = 60;
const MS_PER_SECOND = 1000;

const TIME = new Intl.DateTimeFormat(undefined, { timeStyle: "short" });
const DAY = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short" });
const FULL_DAY = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });
const FULL = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

// Today "10:42", this year "3 Jan", else "3 Jan 2019". Unknown: "".
export function shortDate(seconds) {
  if (seconds === null) return "";

  const date = new Date(seconds * MS_PER_SECOND);
  const now = new Date();

  if (date.toDateString() === now.toDateString()) return TIME.format(date);
  if (date.getFullYear() === now.getFullYear()) return DAY.format(date);
  return FULL_DAY.format(date);
}

export function fullDate(seconds) {
  return seconds === null ? "Unknown date" : FULL.format(new Date(seconds * MS_PER_SECOND));
}

// "Ana <ana@x.com>, bob@x.com" → "Ana, bob@x.com"
export function shortNames(people) {
  return people.replace(/ <[^<>]*>/g, "");
}

// 2097152 → "2.0 MB"
export function fileSize(bytes) {
  let size = bytes;
  let unit = 0;

  while (size >= SIZE_STEP && unit < SIZE_UNITS.length - 1) {
    size /= SIZE_STEP;
    unit += 1;
  }
  return `${unit ? size.toFixed(1) : size} ${SIZE_UNITS[unit]}`;
}

export function timeLeft(seconds) {
  if (seconds === null) return "";
  if (seconds < SECONDS_PER_MINUTE) return `${seconds} s left`;
  return `${Math.ceil(seconds / SECONDS_PER_MINUTE)} min left`;
}
