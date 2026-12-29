/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at http://mozilla.org/MPL/2.0/. */

/**
 * Chooses what a file shows if some of it has been loaded more than once.
 * Players do that when they change the quality, and after a pause. The runs
 * come from mp4-writer.mjs, with times in units of their track.
 */

const MAX_HOLE = 0.2; // seconds: nobody notices less
const MAX_TOLERANCE = 0.05; // seconds, for clocks that differ a little
const NOTHING = 100; // times worse than something in another quality
// What is loaded once more
const MAX_EDGE = 0.5; // seconds: pictures and sound seldom end together
const MIN_PAUSE = 5; // seconds between two parts
const MAX_PARTS = 5;
// Only so much for a better quality. With more, it would take long, and the
// player may have a reason for the other one, like a slow connection.
const MAX_BETTER = 120; // seconds
const MAX_BETTER_PART = 0.1; // of the film

/** When a sample is decoded. */
export const timeOf = ({ start, times }, i) => start + times[i] - times[0];

/** When the samples before the one with the number `to` end. */
const endOf = (run, to = run.times.length) =>
  to < run.times.length ? timeOf(run, to) : timeOf(run, to - 1) + run.last;

export const lengthOf = run => endOf(run) - run.start;

/** Half a sample: runs that follow each other can overlap by so much. */
const toleranceOf = (run, timescale) =>
  Math.min(lengthOf(run) / run.times.length / 2, MAX_TOLERANCE * timescale);

/**
 * Samples that build on each other: from one that needs no other one, to the
 * next one. Returns [{parts, start, end}]. A part is {run, from, to}, with
 * the numbers of its samples.
 */
function groupsOf(runs, timescale) {
  // Some streams never say where a sample needs no other one.
  const known = new Set(
    runs.filter(({ keys }) => keys.includes(1)).map(({ entry }) => entry)
  );
  const groups = [];
  for (const run of runs) {
    const { keys, entry } = run;
    for (let from = 0, to; from < keys.length; from = to) {
      to = from + 1;
      while (to < keys.length && !keys[to]) {
        to++;
      }
      const part = { run, from, to };
      const [start, end] = [timeOf(run, from), endOf(run, to)];
      const before = groups.at(-1);
      const goesOn =
        before?.parts[0].run.entry == entry &&
        Math.abs(start - before.end) <= toleranceOf(run, timescale);
      if (!keys[from] && goesOn) {
        before.parts.push(part);
        before.end = end;
      } else if (keys[from] || !known.has(entry)) {
        groups.push({ parts: [part], start, end });
      }
    }
  }
  return groups;
}

/** The way through the groups with the fewest holes and the best quality. */
function findWay(groups, best, timescale) {
  const costOfHole = (from, to) => {
    const hole = Math.max(0, to - from);
    return hole + NOTHING * Math.max(0, hole - MAX_HOLE * timescale);
  };
  const costOf = ({ parts, start, end }, until) =>
    parts[0].run.entry == best ? 0 : Math.min(end, until) - start;
  const ways = []; // to each group: {cost, before}
  let near = []; // the groups that can come right before the next one
  for (const [i, group] of groups.entries()) {
    const { parts, start } = group;
    const tolerance = toleranceOf(parts[0].run, timescale);
    let way = { cost: costOfHole(groups[0].start, start), before: -1 };
    let last = i - 1;
    while (
      last > 0 &&
      start - groups[last].start <= MAX_TOLERANCE * timescale
    ) {
      last--; // It may begin at the same time.
    }
    // With what has ended long before that, there would be a hole for nothing.
    const earliest = Math.min(start - timescale, groups[last]?.start ?? start);
    near = near.filter(j => groups[j].end >= earliest);
    for (const j of near) {
      const other = groups[j];
      const cost =
        ways[j].cost +
        costOf(other, start) +
        costOfHole(other.end, start) +
        (other.parts.at(-1).run == parts[0].run ? 0 : 1);
      if (start - other.start > tolerance && cost <= way.cost) {
        way = { cost, before: j };
      }
    }
    ways.push(way);
    near.push(i);
  }
  const end = groups.reduce((last, group) => Math.max(last, group.end), 0);
  let [final, least] = [-1, Infinity];
  for (const [i, group] of groups.entries()) {
    const cost =
      ways[i].cost + costOf(group, Infinity) + costOfHole(group.end, end);
    if (cost <= least) {
      [final, least] = [i, cost];
    }
  }
  const found = [];
  for (let i = final; i >= 0; i = ways[i].before) {
    found.push(groups[i]);
  }
  return found.reverse();
}

/**
 * What the file shows, in the order of time: [{run, from, to}]. `best` is the
 * entry with the wanted quality.
 */
export function arrange(runs, best, timescale) {
  const isInOrder = runs.every(
    (run, i) =>
      !i || run.start >= endOf(runs[i - 1]) - toleranceOf(run, timescale)
  );
  if (isInOrder) {
    return runs.map(run => ({ run, from: 0, to: run.times.length }));
  }
  const groups = groupsOf(runs, timescale).sort((a, b) => a.start - b.start);
  const way = findWay(groups, best, timescale);
  const shown = [];
  for (const [i, { parts }] of way.entries()) {
    const next = way[i + 1];
    const until = next
      ? next.start - toleranceOf(next.parts[0].run, timescale)
      : Infinity;
    for (const { run, from, to } of parts) {
      let end = to;
      while (end > from && timeOf(run, end - 1) >= until) {
        end--;
      }
      const before = shown.at(-1);
      if (before?.run == run && before.to == from) {
        before.to = end;
      } else if (end > from) {
        shown.push({ run, from, to: end });
      }
    }
  }
  return shown;
}

/**
 * What a file of this duration still needs: [{from, to, why}]. That is "hole"
 * or "edge" if nothing is there, in the middle or at one of the ends, and
 * "quality" if it is there, but not in the wanted one. `shown` comes from
 * arrange().
 */
export function restOf(shown, best, timescale, duration) {
  const maxHole = MAX_HOLE * timescale;
  const holes = [];
  const others = []; // in another quality
  let end = 0;
  for (const [i, { run, from, to }] of shown.entries()) {
    const start = timeOf(run, from);
    if (start - end > maxHole) {
      holes.push({ from: end, to: start, why: i ? "hole" : "edge" });
    }
    const next = shown[i + 1];
    end = Math.min(
      endOf(run, to),
      next ? timeOf(next.run, next.from) : Infinity
    );
    if (run.entry != best) {
      // Some streams have many short pieces.
      const last = others.at(-1);
      if (last && start - last.to <= maxHole) {
        last.to = end;
      } else {
        others.push({ from: start, to: end, why: "quality" });
      }
    }
  }
  if (duration - end > maxHole) {
    holes.push({ from: end, to: duration, why: "edge" });
  }
  return [
    ...holes,
    ...others.filter(({ from, to }) => to - from > maxHole),
  ].sort((a, b) => a.from - b.from);
}

/**
 * What a player should load once more: [{from, to}] in seconds. `rest` has the
 * answers of restOf() for all tracks, also in seconds. Not everything in it is
 * worth the time.
 */
export function partsToLoad(rest, duration) {
  const better = rest.filter(({ why }) => why == "quality");
  const seconds = better.reduce((sum, { from, to }) => sum + to - from, 0);
  const isTooMuch = seconds > Math.max(MAX_BETTER, duration * MAX_BETTER_PART);
  const parts = [];
  for (const { from, to, why } of rest.toSorted((a, b) => a.from - b.from)) {
    const last = parts.at(-1);
    if (why == "quality" ? isTooMuch : why == "edge" && to - from <= MAX_EDGE) {
      continue;
    }
    if (last && from - last.to < MIN_PAUSE) {
      last.to = Math.max(last.to, to);
    } else {
      parts.push({ from, to });
    }
  }
  return parts.slice(0, MAX_PARTS);
}
