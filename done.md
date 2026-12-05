# Done Tracker

- Initialized project structure
- Added volume control (SynthesisConfig.volume) to speech_synth.py
- Added volume Scale to reader_gui.py UI
- Wired volume control to StreamingReader.set_volume()
- All 8 self-tests pass

## Web app (`web/`) — free, serverless PDF→audiobook
- Scaffolded Vite + React (JSX) SPA
- PDF extraction with pdfjs-dist (lines grouped by position)
- Text cleaning: repeated header/footer + page-number removal, de-hyphenation, paragraph join
- Sentence chunking (ported from Python `split_chunks`)
- Kokoro-82M TTS in a Web Worker (WebGPU fp32 → WASM q8 fallback)
- Sequential Web Audio player with lookahead synthesis cache + play/pause/seek/speed/volume/voice
- IndexedDB library with playback-position resume
- Dark Spotify-style player UI (upload, library, reader, player bar)
- `npm run build` passes; 6/6 text tests pass
- Deferred: OCR, list virtualization, audio export

## Cleanup
- Removed the Python desktop app (`pdf_extractor.py`, `speech_synth.py`, `reader_gui.py`, `requirements.txt`)
- Root README now points to `web/`