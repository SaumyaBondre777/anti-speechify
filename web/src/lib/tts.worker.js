// Web Worker: runs Kokoro-82M locally via kokoro-js. Never blocks the UI thread.
import { KokoroTTS } from "kokoro-js";

const MODEL_ID = "onnx-community/Kokoro-82M-v1.0-ONNX";

let tts = null;
let device = null;

async function loadModel() {
  // Prefer WebGPU (fp32, ~10x realtime); fall back to WASM (q8).
  const attempts = [
    { device: "webgpu", dtype: "fp32" },
    { device: "wasm", dtype: "q8" },
  ];
  let lastErr;
  for (const attempt of attempts) {
    try {
      self.postMessage({ type: "status", status: `loading (${attempt.device})` });
      tts = await KokoroTTS.from_pretrained(MODEL_ID, {
        dtype: attempt.dtype,
        device: attempt.device,
        progress_callback: (p) => {
          if (p?.status === "progress" && typeof p.progress === "number") {
            self.postMessage({ type: "progress", progress: p.progress });
          }
        },
      });
      device = attempt.device;
      self.postMessage({ type: "ready", device });
      return;
    } catch (err) {
      lastErr = err;
    }
  }
  throw lastErr || new Error("Could not load the voice model.");
}

self.onmessage = async (e) => {
  const msg = e.data;
  if (msg.type === "init") {
    try {
      if (!tts) await loadModel();
    } catch (err) {
      self.postMessage({ type: "error", message: String(err?.message || err) });
    }
    return;
  }

  if (msg.type === "synthesize") {
    const { id, text, voice = "af_heart", speed = 1 } = msg;
    try {
      if (!tts) await loadModel();
      const audio = await tts.generate(text, { voice, speed });
      const samples = audio.audio; // Float32Array
      self.postMessage(
        { type: "audio", id, samples, sampleRate: audio.sampling_rate },
        [samples.buffer]
      );
    } catch (err) {
      self.postMessage({ type: "error", id, message: String(err?.message || err) });
    }
  }
};
