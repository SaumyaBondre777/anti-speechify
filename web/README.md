# Voice Engine — Web

Turn any (text-based) PDF into an audiobook with realistic narration, right in the
browser. Free, private, no server — the voice model runs locally via
[Kokoro-82M](https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX).

## Run

```bash
cd web
npm install
npm run dev
```

Open the printed URL (usually http://localhost:5173). Drop a PDF and press play.

The first play downloads the voice model (~88 MB on CPU/WASM, ~310 MB on
WebGPU), then it is cached by the browser.

## How it works

1. **Extract** — `pdfjs-dist` reads text per page.
2. **Clean** — repeated headers/footers and page numbers are stripped, paragraphs
   rejoined (`src/lib/text.js`).
3. **Chunk** — sentence groups of ~250 chars.
4. **Synthesize** — Kokoro-82M runs in a Web Worker (`src/lib/tts.worker.js`),
   chunked with a lookahead cache so playback starts fast.
5. **Play** — Web Audio API with play/pause/seek/speed/volume (`src/lib/player.js`).
6. **Persist** — IndexedDB keeps the library and your position (`src/lib/storage.js`).

## Scripts

```bash
npm run dev      # dev server
npm run build    # production build to dist/
npm run preview  # serve the production build
npm test         # text-utility tests (node --test)
```

## Known limits (MVP)

- Text PDFs only — scanned PDFs (no text layer) show an error. OCR is not included.
- The whole chunk list renders at once; very large books may be heavy (virtualize later).
- Speed uses audio `playbackRate` (instant, slight pitch change) instead of re-synthesizing.
