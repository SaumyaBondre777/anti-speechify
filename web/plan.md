# Web Audiobook App — Plan

> Track execution with the checkboxes below. Design lives in `DESIGN.md`.

**Goal:** Free, serverless web app that converts PDFs into realistically-narrated audiobooks with a Spotify-style player.

**Architecture:** Pure client-side SPA (Vite + React + JSX). PDF text extracted with `pdfjs-dist`, cleaned, chunked, synthesized locally with `kokoro-js` inside a Web Worker with a lookahead cache, played with the Web Audio API, persisted in IndexedDB.

**Tech Stack:** React 18 (JSX), Vite, kokoro-js, pdfjs-dist, Web Audio API, IndexedDB.

## Global Constraints
- JavaScript + JSX only (no TypeScript).
- No backend, no accounts, no paid services.
- Everything runs in the browser; the only network use is the one-time model download from Hugging Face.

## Review Focus
- A PDF with no extractable text (scanned) → clear "no text found" message, not a crash.
- Repeated header/footer lines across pages → removed, not narrated.
- Very long books (1000+ chunks) → synthesis stays ahead of playback, UI never freezes.
- Switching books mid-playback → old audio stops, no overlapping sound.
- Closing/reloading the tab → position is saved and resumes.

---

## Tasks

### Task 1: Scaffold the app ✅
- [x] Vite React (JSX) project: `package.json`, `vite.config.js`, `index.html`, `src/main.jsx`.
- [x] Deps: `react`, `react-dom`, `kokoro-js`, `pdfjs-dist`; dev: `vite`, `@vitejs/plugin-react`.
- [x] `npm install` succeeds.

### Task 2: Text utilities (pure, tested) ✅
- [x] `src/lib/text.js`: `splitChunks`, `cleanPages`, `isPageNumber`.
- [x] `src/lib/text.test.mjs`: node:test checks.
- [x] `node --test` passes (6/6).

### Task 3: PDF extraction ✅
- [x] `src/lib/pdf.js`: `extractBook(file)` via `pdfjs-dist`; groups items into lines.
- [x] Clear error when a PDF has no text layer.

### Task 4: TTS worker ✅
- [x] `src/lib/tts.worker.js`: loads `KokoroTTS` (WebGPU fp32 → WASM q8 fallback), transfers audio back.
- [x] `src/lib/tts.js`: main-thread client (`init`, `synthesize`, status/progress/error).

### Task 5: Player + synthesis orchestrator ✅
- [x] `src/lib/player.js`: sequential Web Audio player + lookahead cache; play/pause/stop/seek/prev/next/rate/volume/voice.
- [x] Guards against overlapping audio (generation token).

### Task 6: Storage ✅
- [x] `src/lib/storage.js`: IndexedDB `saveBook/listBooks/getBook/deleteBook/saveProgress`.

### Task 7: UI ✅
- [x] `App.jsx`: library + reader views.
- [x] `components/Uploader.jsx`, `Library.jsx`, `Reader.jsx`.
- [x] `styles.css`: dark Spotify-style layout with fixed player bar.

### Task 8: Persist + resume ✅
- [x] Position saved per chunk; restored on open.

### Task 9: Verify + commit ✅
- [x] `npm run build` passes.
- [x] `node --test` passes.
- [x] Committed.

## Deferred (not in MVP)
- OCR for scanned PDFs (Tesseract.js).
- Virtualized chunk list for very large books.
- Exporting audio to files.
