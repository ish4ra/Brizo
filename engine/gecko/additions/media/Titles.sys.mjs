/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Finds names that people understand for what they save: in the names of files,
 * and in what a page says about itself.
 */

const MAX_TITLE = 120;
const MIN_LETTERS = 3;
const MAX_SLOGAN = 3; // words

const USUAL_NAME =
  /^(?:(?:audio|clip|default|dash|download|embed|file|film|hls|index|init|main|manifest|master|media|movie|mp4|output|play|player|playlist|reels?|sound|source|story|stream|track|video)|\d+[kp]|[\W\d_])*$/i;
const CODE =
  /^(?:\d{6,}|(?=\S*\d)(?=\S*[a-f])[\da-f]{6,}|(?=\S*\d)(?=\S*[a-z])\S{8,}|\S{25,})$/i;
const LONG_NUMBER = /(?<!\d)\d{9,}(?!\d)/; // the time or the number of an upload
const FORMAT =
  /^(?:\d{3,4}p\d*|\d+x\d+p?|\d+(?:fps|k|kbps)|av1|avc\d?|dash|fhd|fmp4|h26[45]|hd|hevc|high|hls|hq|index|low|lq|m3u8|m4v|manifest|master|medium|mobile|mov|mp4|mpd|ogv|playlist|sd|uhd|vp\d+|webm)$/i;
// The same at the end of a name, where other words can belong to the title
const QUALITY =
  /(?:[ _-]+(?:\d{3,4}p\d*|\d{3,4}x\d{3,4}|[hx]\.?26[45]|\d+fps))+$/i;
const SEPARATOR = /(\s+[-\u2013\u2014|\u00b7\u2022/:]\s+)/;
const LOOSE_END = /[\s\-\u2013\u2014|\u00b7\u2022/:,(]+$/;

const lettersOf = text => text.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");

/** Not too long, and without half a word at the end. */
function shorten(text) {
  const clean = text.replace(/\s+/g, " ").trim();
  if (clean.length <= MAX_TITLE) {
    return clean;
  }
  const start = clean.slice(0, MAX_TITLE + 1);
  const end = start.lastIndexOf(" ");
  return start
    .slice(0, end > MAX_TITLE / 2 ? end : MAX_TITLE)
    .replace(LOOSE_END, "");
}

// --- Files -------------------------------------------------------------------

/** Whether many files have this name. */
export const isUsualName = name => USUAL_NAME.test(name);

/** What the names of the same video have in common, whatever the quality is. */
export const coreOf = name =>
  name
    .split(/[\s._-]+/)
    .filter(word => word && !FORMAT.test(word))
    .join(" ")
    .toLowerCase();

/** A title from the name of a file, or "" if only machines understand it. */
export function titleFrom(name) {
  const parts = name.replace(/^.*[\\/]/, "").split(".");
  if (/^[a-z0-9]{1,5}$/i.test(parts.at(-1))) {
    parts.pop();
  }
  while (FORMAT.test(parts.at(-1))) {
    parts.pop();
  }
  const text = parts
    .join(".")
    .replace(QUALITY, "")
    .replace(/[_+\s]+/g, " ")
    .trim();
  const words = text.split(/[ .-]+/);
  const codes = words.filter(word => CODE.test(word)).length;
  return text.length < MIN_LETTERS ||
    isUsualName(text) ||
    LONG_NUMBER.test(text) ||
    codes * 3 > words.length
    ? ""
    : shorten(text);
}

// --- Pages -------------------------------------------------------------------

/** Whether a text is only the name of the website. */
function isSite(text, host) {
  const names = host.split(".").map(lettersOf);
  return [...names, names.slice(-2).join("")].includes(lettersOf(text));
}

/** Some websites have the number of new messages in front of the title. */
export const withoutCount = title =>
  title.replace(/^\s*\(\d+\+?\)\s*/, "").trim();

/** A title without the name of the website, or "" if there is nothing else. */
export function cleanTitle(title, host) {
  const text = withoutCount(title);
  const parts = text.split(SEPARATOR);
  if (parts.length > 2 && isSite(parts.at(-1), host)) {
    parts.splice(-2);
  } else if (parts.length > 2 && isSite(parts[0], host)) {
    parts.splice(0, 2);
    if (parts.join("").split(/\s+/).length <= MAX_SLOGAN) {
      return "";
    }
  }
  const rest = parts.join("").trim();
  // "The Mountain on Vimeo"
  const [, name, site] = rest.match(/^(.+) on (\S+)$/) ?? [];
  if (name && isSite(site, host)) {
    return shorten(name);
  }
  // "Vimeo Video Player"
  const [, first, others = ""] = rest.match(/^(\S+)\s*(.*)$/) ?? [];
  const isOnlySite = !!first && isSite(first, host) && isUsualName(others);
  return isOnlySite || isSite(rest, host) || isUsualName(rest)
    ? ""
    : shorten(rest);
}

/**
 * Whether what a page says about `own` is about the page at `address`. Many
 * websites go on to the next video and leave everything else as it was.
 */
function isSamePage(own, address) {
  const [first, second] = [own, address].map(url => URL.parse(url));
  if (!first || !second) {
    return false;
  }
  const lastOf = ({ pathname }) =>
    pathname.split("/").findLast(part => part) ?? "";
  const last = lastOf(first);
  return (
    last == lastOf(second) &&
    [...first.searchParams].every(
      ([name, value]) => second.searchParams.get(name) == value
    ) &&
    // The rest of an address like "/watch?v=123" is the same for all videos.
    (!!first.search || !second.search || /\d|-/.test(last))
  );
}

/**
 * The title of a page, or "" if it only has the name of the website. A page is
 * {address, host, title, headings, about: {address, title, text}}, where
 * `about` is what it tells search engines and other websites.
 */
export function titleOfPage({ address, host, title, headings = [], about }) {
  // The part of a title that also is a heading is the name itself.
  const heading = headings.find(
    text =>
      lettersOf(text).length >= MIN_LETTERS &&
      title.includes(text) &&
      !isSite(text, host) &&
      !isUsualName(text)
  );
  if (heading) {
    return shorten(heading);
  }
  const own = cleanTitle(title, host);
  if (own || !about || !isSamePage(about.address, address)) {
    return own;
  }
  // "9.9K views · 339 reactions | Name of the video | Author"
  const isInTitle = about.text && about.title.includes(about.text);
  return isInTitle ? shorten(about.text) : cleanTitle(about.title, host);
}
