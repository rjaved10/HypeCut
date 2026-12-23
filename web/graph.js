/**
 * Squeezes values into at most `columns` bars. Each bar shows its highest
 * value, so a short spike in a long stream never gets averaged away.
 */
export function toColumns(values, columns) {
  const per = Math.max(1, Math.ceil(values.length / Math.max(1, columns)));
  const bars = [];
  for (let i = 0; i < values.length; i += per) {
    bars.push({ from: i, to: Math.min(values.length, i + per), value: Math.max(...values.slice(i, i + per)) });
  }
  return { per, bars };
}

export class Graph {
  constructor(canvas, tip, { onSeek, format }) {
    Object.assign(this, { canvas, tip, format, data: null, time: 0 });
    new ResizeObserver(() => this.draw()).observe(canvas);
    matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => this.draw());
    canvas.addEventListener('click', (event) => this.data && onSeek(this.timeAt(event)));
    canvas.addEventListener('pointermove', (event) => this.hover(event));
    canvas.addEventListener('pointerleave', () => (tip.hidden = true));
  }

  show(data) {
    this.data = data;
    this.time = 0;
    this.draw();
  }

  setTime(time) {
    this.time = time;
    this.draw();
  }

  timeAt(event) {
    const box = this.canvas.getBoundingClientRect();
    const part = Math.min(1, Math.max(0, (event.clientX - box.left) / box.width));
    return part * this.data.duration;
  }

  hover(event) {
    if (!this.data) return;
    const { values, chat, step } = this.data;
    const time = this.timeAt(event);
    const index = Math.min(values.length - 1, Math.floor(time / step));
    const box = this.canvas.getBoundingClientRect();
    this.tip.textContent = `${this.format(index * step)} · score ${values[index].toFixed(1)} · ${chat[index] ?? 0} chat messages`;
    this.tip.hidden = false;
    const half = this.tip.offsetWidth / 2;
    this.tip.style.left = `${Math.min(box.width - half, Math.max(half, event.clientX - box.left))}px`;
  }

  draw() {
    const { canvas, data } = this;
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    if (!width || !data) return;
    const scale = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    const ctx = canvas.getContext('2d');
    ctx.scale(scale, scale);
    const color = (name) => getComputedStyle(this.probe(name)).color;

    const { values, moments, step, duration } = data;
    const { bars } = toColumns(values, width / 4);
    const top = Math.max(1, ...values);
    const base = height - 18;
    const quiet = color('--quiet');
    const accent = color('--accent');
    for (const bar of bars) {
      const from = bar.from * step;
      const to = Math.min(duration, bar.to * step);
      const x = (from / duration) * width;
      const slot = ((to - from) / duration) * width;
      const barWidth = Math.min(24, Math.max(1, slot - 2));
      const tall = (bar.value / top) * (base - 4);
      ctx.fillStyle = moments.some((m) => m.peak < to && m.peak >= from) ? accent : quiet;
      ctx.beginPath();
      ctx.roundRect(x + (slot - barWidth) / 2, base - tall, barWidth, tall, [Math.min(4, barWidth / 2, tall), Math.min(4, barWidth / 2, tall), 0, 0]);
      ctx.fill();
    }
    ctx.fillStyle = color('--axis');
    ctx.fillRect(0, base, width, 1);
    ctx.fillStyle = color('--ink-soft');
    ctx.font = '12px system-ui, sans-serif';
    [0, 0.25, 0.5, 0.75, 1].forEach((part) => {
      ctx.textAlign = part === 0 ? 'left' : part === 1 ? 'right' : 'center';
      ctx.fillText(this.format(part * duration), part * width, height - 3);
    });
    ctx.fillStyle = color('--ink');
    ctx.fillRect(Math.min(width - 2, (this.time / duration) * width), 0, 2, base);
  }

  // Canvas can't read light-dark() itself, so an element resolves it.
  probe(name) {
    this.swatch ??= this.canvas.parentElement.appendChild(Object.assign(document.createElement('i'), { hidden: true }));
    this.swatch.style.color = `var(${name})`;
    return this.swatch;
  }
}
