// Main-thread client for the TTS worker. Keeps one init in flight and
// routes synthesized audio back by request id.
export class TtsClient {
  constructor() {
    this.worker = new Worker(new URL("./tts.worker.js", import.meta.url), {
      type: "module",
    });
    this.ready = false;
    this.device = null;
    this._pending = new Map();
    this._statusCb = null;
    this._progressCb = null;
    this._initPromise = null;
    this._initResolve = null;
    this._initReject = null;

    this.worker.onmessage = (e) => this._onMessage(e.data);
  }

  onStatus(cb) {
    this._statusCb = cb;
  }
  onProgress(cb) {
    this._progressCb = cb;
  }

  init() {
    if (this._initPromise) return this._initPromise;
    this._initPromise = new Promise((resolve, reject) => {
      this._initResolve = resolve;
      this._initReject = reject;
      this.worker.postMessage({ type: "init" });
    });
    return this._initPromise;
  }

  synthesize({ id, text, voice, speed }) {
    return new Promise((resolve, reject) => {
      this._pending.set(id, { resolve, reject });
      this.worker.postMessage({ type: "synthesize", id, text, voice, speed });
    });
  }

  _onMessage(msg) {
    if (msg.type === "status") {
      this._statusCb?.(msg.status);
    } else if (msg.type === "progress") {
      this._progressCb?.(msg.progress);
    } else if (msg.type === "ready") {
      this.ready = true;
      this.device = msg.device;
      this._initResolve?.(msg.device);
    } else if (msg.type === "audio") {
      const p = this._pending.get(msg.id);
      if (p) {
        this._pending.delete(msg.id);
        p.resolve({ samples: msg.samples, sampleRate: msg.sampleRate });
      }
    } else if (msg.type === "error") {
      if (msg.id && this._pending.has(msg.id)) {
        const p = this._pending.get(msg.id);
        this._pending.delete(msg.id);
        p.reject(new Error(msg.message));
      } else {
        this._initReject?.(new Error(msg.message));
      }
    }
  }

  destroy() {
    this.worker.terminate();
  }
}
