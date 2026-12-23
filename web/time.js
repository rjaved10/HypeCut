// Used by both the server and the browser, so keep it free of Node and DOM APIs.

/** "1:02:03", "02:03" or "02:03.5" -> seconds. Returns null if it isn't a time. */
export function parseTime(text) {
  const match = /^(?:(\d+):)?(\d{1,2}):(\d{2}(?:\.\d+)?)$/.exec(String(text).trim());
  if (!match) return null;
  const [, hours = '0', minutes, seconds] = match;
  if (Number(seconds) >= 60) return null;
  if (match[1] !== undefined && Number(minutes) >= 60) return null;
  return Number(hours) * 3600 + Number(minutes) * 60 + Number(seconds);
}

/** Seconds -> "2:03" or "1:02:03". */
export function formatTime(seconds) {
  const whole = Math.max(0, Math.floor(seconds));
  const h = Math.floor(whole / 3600);
  const m = Math.floor((whole % 3600) / 60);
  const s = String(whole % 60).padStart(2, '0');
  return h > 0 ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`;
}

/**
 * How many messages have been sent by time `t`, given messages sorted by `t`.
 * A binary search, so jumping anywhere in a six hour log costs the same as playing.
 */
export function countAt(messages, t) {
  let low = 0;
  let high = messages.length;
  while (low < high) {
    const mid = (low + high) >> 1;
    if (messages[mid].t <= t) low = mid + 1;
    else high = mid;
  }
  return low;
}

/** The last `limit` messages that should be on screen at time `t`. */
export function visibleAt(messages, t, limit) {
  const end = countAt(messages, t);
  return messages.slice(Math.max(0, end - limit), end);
}
