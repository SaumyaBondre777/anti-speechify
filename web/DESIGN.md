# Web Audiobook App — Design

**Goal:** A free, serverless web app that turns any text PDF into an audiobook with realistic narration and lets you listen with a Spotify-style player.

## Approach (approved)
Pure client-side static SPA. No backend, no accounts, no cost. Cloud TTS ruled out (not free/local); Node/Python backend ruled out (desktop app already exists, web MVP should just open).

## Stack
- Vite + React + **JSX (JavaScript, no TypeScript)**
- `kokoro-js` — Kokoro-82M TTS, 100% in-browser via Transformers.js/onnxruntime-web (Apache-2.0)
- `pdfjs-dist` — PDF text extraction in the browser
- Web Audio API — playback, volume, speed
- Web Worker — synthesis off the UI thread
- IndexedDB — library, chunks, progress, settings

## Pipeline
1. **Ingest** — user drops a PDF → `pdfjs-dist` extracts text per page.
2. **Clean** — strip repeated headers/footers and page numbers, rejoin paragraphs, drop hyphenated line broken words.
3. **Chunk** — sentence groups ~250 chars (port of `split_chunks`).
4. **Synthesize** — Kokoro-82M in a Web Worker, one chunk at a time, lookahead cache ahead of the playhead (port of `StreamingReader` idea). WebGPU→fp32, WASM→q8 fallback.
5. **Play** — Web Audio sequential player: gain node for volume, `playbackRate` for speed, seek by chunk.
6. **Persist** — IndexedDB: books (text + chunks), playback position, settings.

## MVP scope
- Text-based PDFs only (scanned/OCR deferred — Tesseract.js is heavy/slow).
- Default voice `af_heart`, small voice picker.
- Library, player (play/pause/prev/next/seek), speed, volume, resume, delete.
- No accounts, no sync, no server.

## Non-goals
- OCR, multi-user, cloud sync, exporting audio files (may add later).
