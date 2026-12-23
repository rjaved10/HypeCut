import { countAt, formatTime, parseTime, visibleAt } from '/time.js';
import { Graph } from '/graph.js';

const CHAT_LINES = 150;
const FOUND_BY = { loud: 'sound', words: 'speech', chat: 'chat' };
const $ = (id) => document.getElementById(id);
const video = $('video');
let recording = null;
let shown = -1;
let cam = null; // the facecam box, as parts of the picture from 0 to 1
let drawing = false;
let job = null;

const graph = new Graph($('graph'), $('tip'), { onSeek: seek, format: formatTime });

async function api(url, data) {
  const response = await fetch(url, data && {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(data),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error);
  return result;
}

function notice(message) {
  $('notice').textContent = message;
  $('notice').hidden = !message;
}

function element(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

function seek(time) {
  video.currentTime = time;
}

/** Keeps tenths, which matter when cutting: 83.4 -> "1:23.4". */
function fineTime(seconds) {
  const tenths = Math.floor(seconds * 10 + 1e-6);
  const rest = tenths % 10;
  return formatTime(Math.floor(tenths / 10)) + (rest ? `.${rest}` : '');
}

// ---- Opening a recording ----

async function open(id) {
  const loaded = await api(`/api/recordings/${id}`);
  // Someone may have picked another recording while this one was loading.
  if ($('recording').value !== id) return;
  recording = loaded;
  shown = -1;
  setCam(null);
  setDrawing(false);
  video.src = `/api/recordings/${id}/video`;
  $('clip').reset();
  layoutChanged();
  $('speech-label').hidden = !recording.canTranscribe || recording.hasTranscript;
  showAnalysis(null);
  setCaptions(recording.hasTranscript);
  update();
  notice(recording.skipped ? `Skipped ${recording.skipped} chat lines that couldn't be read.` : '');
}

function setCaptions(possible) {
  $('captions').disabled = !possible;
  $('captions').checked = possible;
  $('captions-label').title = possible ? '' : 'Captions need the speech written down first.';
}

// ---- Slow work ----

/** Starts a job and waits for it. Returns its result, or null if it was cancelled. */
async function runJob(url, data) {
  if (job) throw new Error('Wait for the current job, or cancel it.');
  job = 'starting';
  $('find').disabled = $('export').disabled = true;
  try {
    let status = await api(url, data);
    job = status.id;
    $('job').hidden = false;
    while (status.state === 'waiting' || status.state === 'running') {
      $('job-text').textContent = status.message;
      $('job-bar').value = status.progress;
      await new Promise((resolve) => setTimeout(resolve, 300));
      status = await api(`/api/jobs/${status.id}`);
    }
    if (status.state === 'failed') throw new Error(status.message);
    return status.result;
  } finally {
    job = null;
    $('job').hidden = true;
    $('find').disabled = $('export').disabled = false;
  }
}

async function findMoments() {
  const { id } = recording;
  notice('');
  const result = await runJob(`/api/recordings/${id}/analyse`, {
    clips: Number($('count').value),
    transcribe: $('speech').checked && !$('speech-label').hidden,
  });
  if (!result || recording.id !== id) return;
  if (result.hasTranscript && !recording.hasTranscript) {
    recording.hasTranscript = true;
    $('speech-label').hidden = true;
    setCaptions(true);
  }
  showAnalysis(result);
}

async function exportClip() {
  const start = parseTime($('start').value);
  const end = parseTime($('end').value);
  if (start === null || end === null) return notice('Write times like 1:23 or 1:23.5.');
  notice('');
  const made = await runJob(`/api/recordings/${recording.id}/clips`, {
    start, end, cam,
    name: $('name').value || $('headline').value,
    headline: $('headline').value,
    layout: $('layout').value,
    captions: $('captions').checked,
  });
  if (made) {
    notice(`Saved ${made.file}`);
    await showClips();
  }
}

// ---- Showing results ----

function showAnalysis(result) {
  $('caption').textContent = result
    ? `Excitement every ${result.graph.step} seconds, from sound, speech and chat. Moments are blue. Click to jump.`
    : 'Press "Find moments" to see where the action is.';
  graph.show(result && { ...result.graph, moments: result.moments, duration: recording.duration });
  const rows = (result?.moments ?? []).map((moment) => {
    const jump = element('button', { type: 'button', textContent: `${formatTime(moment.start)} – ${formatTime(moment.end)}` });
    jump.addEventListener('click', () => {
      seek(moment.start);
      $('start').value = fineTime(moment.start);
      $('end').value = fineTime(moment.end);
      $('name').value = moment.title;
    });
    const chat = moment.words.length ? `Chat: ${moment.words.join(', ')}` : '';
    return element('tr', {},
      element('td', {}, jump),
      element('td', { textContent: moment.score.toFixed(1) }),
      element('td', { textContent: moment.why.map((w) => FOUND_BY[w]).join(', ') }),
      element('td', { textContent: moment.title }, element('div', { className: 'empty', textContent: chat })),
    );
  });
  if (!rows.length) {
    const text = result ? 'Nothing stood out in this recording.' : 'Nothing yet.';
    rows.push(element('tr', {}, element('td', { colSpan: 4, className: 'empty', textContent: text })));
  }
  $('moments').replaceChildren(...rows);
}

async function showClips() {
  const clips = await api('/api/clips');
  const items = clips.map(({ file, size }) => element('li', {},
    element('a', { href: `/clips/${file}`, target: '_blank', textContent: file }),
    ` ${(size / 1e6).toFixed(1)} MB`,
  ));
  if (!items.length) items.push(element('li', { className: 'empty', textContent: 'Clips you export show up here.' }));
  $('clips').replaceChildren(...items);
}

function update() {
  if (!recording) return;
  graph.setTime(video.currentTime);
  const count = countAt(recording.messages, video.currentTime);
  if (count === shown) return;
  shown = count;
  const list = $('chat');
  list.replaceChildren(...visibleAt(recording.messages, video.currentTime, CHAT_LINES).map((message) =>
    element('li', {},
      element('time', { textContent: formatTime(message.t) }),
      element('b', { textContent: message.user }),
      `: ${message.text}`,
    ),
  ));
  list.scrollTop = list.scrollHeight;
}

// "timeupdate" only fires a few times a second, which makes chat feel late.
function follow() {
  update();
  if (!video.paused && !video.ended) requestAnimationFrame(follow);
}

// ---- The facecam box ----

function layoutChanged() {
  const split = $('layout').value === 'split';
  $('draw').hidden = !split;
  if (!split) setDrawing(false);
  placeOverlay();
}

function setDrawing(on) {
  drawing = on;
  $('draw').textContent = on ? 'Drag on the video…' : cam ? 'Redraw facecam box' : 'Draw facecam box';
  if (on) video.pause();
  placeOverlay();
}

function setCam(box) {
  cam = box;
  $('box').hidden = !box;
  if (box) {
    Object.assign($('box').style, {
      left: `${box.x * 100}%`, top: `${box.y * 100}%`, width: `${box.w * 100}%`, height: `${box.h * 100}%`,
    });
  }
}

/** Lines the overlay up with the picture itself, not the black bars beside it. */
function placeOverlay() {
  const visible = $('layout').value === 'split' && video.videoWidth > 0;
  $('pick').hidden = !visible;
  // Out of the way of the video's own buttons unless a box is being drawn.
  $('pick').classList.toggle('passive', !drawing);
  if (!visible) return;
  const scale = Math.min(video.clientWidth / video.videoWidth, video.clientHeight / video.videoHeight);
  const width = video.videoWidth * scale;
  const height = video.videoHeight * scale;
  Object.assign($('pick').style, {
    width: `${width}px`, height: `${height}px`,
    left: `${(video.clientWidth - width) / 2}px`, top: `${(video.clientHeight - height) / 2}px`,
  });
}

$('pick').addEventListener('pointerdown', (down) => {
  if (!drawing) return;
  down.preventDefault(); // or the drag would select the text it passes over
  const area = $('pick').getBoundingClientRect();
  const at = (event) => [
    Math.min(1, Math.max(0, (event.clientX - area.left) / area.width)),
    Math.min(1, Math.max(0, (event.clientY - area.top) / area.height)),
  ];
  const [x0, y0] = at(down);
  const move = (event) => {
    const [x1, y1] = at(event);
    setCam({ x: Math.min(x0, x1), y: Math.min(y0, y1), w: Math.abs(x1 - x0), h: Math.abs(y1 - y0) });
  };
  const stop = () => {
    window.removeEventListener('pointermove', move);
    window.removeEventListener('pointerup', stop);
    window.removeEventListener('pointercancel', stop);
    // A plain click isn't a box.
    if (cam && (cam.w < 0.02 || cam.h < 0.02)) setCam(null);
    setDrawing(!cam);
  };
  window.addEventListener('pointermove', move);
  window.addEventListener('pointerup', stop);
  window.addEventListener('pointercancel', stop);
});

// ---- Buttons ----

const guard = (action) => (event) => {
  event?.preventDefault();
  if (recording) Promise.resolve(action()).catch((error) => notice(error.message));
};
video.addEventListener('play', follow);
for (const name of ['seeking', 'seeked', 'timeupdate']) video.addEventListener(name, update);
video.addEventListener('error', () => notice("This browser can't play that video file."));
video.addEventListener('loadedmetadata', placeOverlay);
new ResizeObserver(placeOverlay).observe(video);
$('find').addEventListener('click', guard(findMoments));
$('clip').addEventListener('submit', guard(exportClip));
$('job-cancel').addEventListener('click', guard(() => job && job !== 'starting' && api(`/api/jobs/${job}/cancel`, {})));
$('set-start').addEventListener('click', () => ($('start').value = fineTime(video.currentTime)));
$('set-end').addEventListener('click', () => ($('end').value = fineTime(video.currentTime)));
$('layout').addEventListener('change', layoutChanged);
$('draw').addEventListener('click', () => setDrawing(!drawing));
$('recording').addEventListener('change', () => open($('recording').value).catch((error) => notice(error.message)));

async function begin() {
  await showClips();
  const recordings = await api('/api/recordings');
  $('recording').replaceChildren(...recordings.map(({ id, title }) => element('option', { value: id, textContent: title })));
  if (recordings.length) await open(recordings[0].id);
  else notice('No recordings yet. Run "python scripts/make_sample.py", then reload.');
}
begin().catch((error) => notice(error.message));
