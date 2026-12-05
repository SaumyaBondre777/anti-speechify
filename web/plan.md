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

### Task 1: Scaffold the app
- [ ] Create `web/` Vite React (JSX) project: `package.json`, `vite.config.js`, `index.html`, `src/main.jsx`.
- [ ] Add deps: `react`, `react-dom`, `kokoro-js`, `pdfjs-dist`; dev: `vite`, `@vitejs/plugin-react`.
- [ ] `npm install` succeeds.

### Task 2: Text utilities (pure, tested)
- [ ] `src/lib/text.js`: `splitChunks(text, maxChars)`, `cleanLines(lines)`, `isPageNumber(line)`.
- [ ] `src/lib/text.test.mjs`: node:test checks for chunking + page-number/header removal.
- [ ] `node --test` passes.

### Task 3: PDF extraction
- [ ] `src/lib/pdf.js`: `extractBook(file)` → `{ title, pages:[{lines:[{text,y,height}]}], numPages }` using `pdfjs-dist`.
- [ ] Group text items into lines by y; expose y + page height for margin detection.
- [ ] Throw a clear error when a PDF has no text layer.

### Task 4: TTS worker
- [ ] `src/lib/tts.worker.js`: loads `KokoroTTS` (WebGPU fp32, WASM q8 fallback), handles `init` + `synthesize` messages, posts back `Float32Array` + sample rate (transferred).
- [ ] `src/lib/tts.js`: main-thread client with `init()`, `synthesize(id, text, speed)`, `onAudio`, `onError`.

### Task 5: Player + synthesis orchestrator
- [ ] `src/lib/player.js`: sequential Web Audio player — `play/pause/stop/seek/next/prev/setRate/setVolume`, lookahead synthesis cache.
- [ ] Emits state: current chunk, playing, paused, rate, volume.
- [ ] Guard against overlapping audio when switching books.

### Task 6: Storage
- [ ] `src/lib/storage.js`: IndexedDB helpers `saveBook`, `listBooks`, `getBook`, `deleteBook`, `saveProgress`, `getProgress`.

### Task 7: UI
- [ ] `src/App.jsx`: library view + reader view.
- [ ] `src/components/Uploader.jsx`: drag/drop + file picker; shows extraction/synthesis progress.
- [ ] `src/components/Library.jsx`: list books, open, delete.
- [ ] `src/components/Player.jsx`: play/pause/prev/next, seek, speed, volume, status.
- [ ] `src/components/Reader.jsx`: chunk list, click to jump, highlights current.
- [ ] `src/styles.css`: Spotify-like dark player bar layout.

### Task 8: Persist + resume
- [ ] Save position on pause/seek/unload; restore on open.

### Task 9: Verify + commit
- [ ] `npm run build` passes.
- [ ] `node --test` passes.
- [ ] Commit.

## Done log
- (see ../done.md for repo-level log)
