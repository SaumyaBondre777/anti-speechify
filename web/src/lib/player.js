// Sequential Web Audio player with lookahead synthesis.
// Mirrors the desktop StreamingReader: synthesize a window of chunks ahead of
// the playhead, play them one at a time, expose play/pause/seek/rate/volume.
//
// Speed uses AudioBufferSourceNode.playbackRate (instant, slight pitch shift)
// rather than re-synthesizing, so changing speed never waits on the model.

const MIN_RATE = 0.5;
const MAX_RATE = 2.5;

export class Player {
  constructor({ tts, lookahead = 3, onState } = {}) {
    this.tts = tts;
    this.lookahead = lookahead;
    this.onState = onState || (() => {});

    this.ctx = null;
    this.gain = null;
    this.source = null;

    this.chunks = [];
    this.voice = "af_heart";
    this.index = 0;
    this.rate = 1.0;
    this.volume = 1.0;

    this.playing = false;
    this.paused = false;
    this.generating = false;
    this.error = null;

    this._generation = 0;
    this._cache = new Map(); // index -> AudioBuffer
    this._pending = new Map(); // index -> Promise<AudioBuffer>
  }

  setSource({ chunks, voice = "af_heart", startIndex = 0 }) {
    this.stop();
    this.chunks = chunks;
    this.voice = voice;
    this.index = Math.min(startIndex, Math.max(0, chunks.length - 1));
    this._cache.clear();
    this._pending.clear();
    this.error = null;
    this._emit();
  }

  get total() {
    return this.chunks.length;
  }

  _ensureContext() {
    if (!this.ctx) {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      this.ctx = new Ctx();
      this.gain = this.ctx.createGain();
      this.gain.gain.value = this.volume;
      this.gain.connect(this.ctx.destination);
    }
    if (this.ctx.state === "suspended") this.ctx.resume();
  }

  _toBuffer(samples, sampleRate) {
    const buf = this.ctx.createBuffer(1, samples.length, sampleRate);
    buf.copyToChannel(samples, 0);
    return buf;
  }

  _synth(index) {
    if (this._cache.has(index)) return Promise.resolve(this._cache.get(index));
    if (this._pending.has(index)) return this._pending.get(index);
    const p = this.tts
      .synthesize({ id: `c${index}`, text: this.chunks[index], voice: this.voice, speed: 1 })
      .then(({ samples, sampleRate }) => {
        const buf = this._toBuffer(samples, sampleRate);
        this._cache.set(index, buf);
        this._pending.delete(index);
        return buf;
      })
      .catch((err) => {
        this._pending.delete(index);
        throw err;
      });
    this._pending.set(index, p);
    return p;
  }

  _prefetch() {
    for (let i = this.index; i <= this.index + this.lookahead; i++) {
      if (i < this.chunks.length && !this._cache.has(i) && !this._pending.has(i)) {
        this._synth(i).catch(() => {});
      }
    }
  }

  _trimCache() {
    const lo = this.index - 1;
    const hi = this.index + this.lookahead;
    for (const key of [...this._cache.keys()]) {
      if (key < lo || key > hi) this._cache.delete(key);
    }
  }

  async _run(gen) {
    if (gen !== this._generation || !this.playing || this.paused) return;
    if (this.index >= this.chunks.length) {
      this.playing = false;
      this._emit();
      return;
    }

    this._prefetch();
    if (!this._cache.has(this.index)) {
      this.generating = true;
      this._emit();
    }
    let buffer;
    try {
      buffer = await this._synth(this.index);
    } catch (err) {
      this.error = String(err?.message || err);
      this.playing = false;
      this.generating = false;
      this._emit();
      return;
    }
    this.generating = false;

    if (gen !== this._generation || !this.playing || this.paused) return;

    const src = this.ctx.createBufferSource();
    src.buffer = buffer;
    src.playbackRate.value = this.rate;
    src.connect(this.gain);
    this.source = src;

    src.onended = () => {
      if (gen !== this._generation) return;
      if (!this.playing || this.paused) return;
      this.index += 1;
      this._trimCache();
      this._emit();
      this._run(gen);
    };

    src.start();
    this._emit();
  }

  play() {
    if (!this.chunks.length) return;
    this._ensureContext();
    if (this.paused) {
      this.paused = false;
    } else if (this.playing) {
      return;
    }
    this.playing = true;
    this.error = null;
    this._generation += 1;
    this._run(this._generation);
    this._emit();
  }

  pause() {
    if (!this.playing) return;
    this.paused = true;
    this._generation += 1;
    this._stopSource();
    this._emit();
  }

  stop() {
    this.playing = false;
    this.paused = false;
    this._generation += 1;
    this._stopSource();
    this._emit();
  }

  toggle() {
    if (this.playing && !this.paused) this.pause();
    else this.play();
  }

  seek(index) {
    const clamped = Math.max(0, Math.min(index, this.chunks.length - 1));
    this.index = clamped;
    this._trimCache();
    if (this.playing) {
      this._generation += 1;
      this._stopSource();
      this._run(this._generation);
    }
    this._emit();
  }

  next() {
    this.seek(this.index + 1);
  }
  prev() {
    this.seek(this.index - 1);
  }

  setRate(rate) {
    this.rate = Math.max(MIN_RATE, Math.min(MAX_RATE, Number(rate) || 1));
    if (this.source) this.source.playbackRate.value = this.rate;
    this._emit();
  }

  setVolume(volume) {
    this.volume = Math.max(0, Math.min(2, Number(volume)));
    if (this.gain) this.gain.gain.value = this.volume;
    this._emit();
  }

  setVoice(voice) {
    if (!voice || voice === this.voice) return;
    this.voice = voice;
    this._cache.clear();
    this._pending.clear();
    if (this.playing) {
      this._generation += 1;
      this._stopSource();
      this._run(this._generation);
    }
    this._emit();
  }

  _stopSource() {
    if (this.source) {
      try {
        this.source.onended = null;
        this.source.stop();
      } catch {
        // already stopped
      }
      this.source = null;
    }
  }

  _emit() {
    this.onState({
      index: this.index,
      total: this.total,
      playing: this.playing,
      paused: this.paused,
      generating: this.generating,
      rate: this.rate,
      volume: this.volume,
      error: this.error,
      text: this.chunks[this.index] || "",
    });
  }

  dispose() {
    this.stop();
    this.ctx?.close?.();
    this._cache.clear();
    this._pending.clear();
  }
}
