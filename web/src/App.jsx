import { useEffect, useMemo, useRef, useState } from "react";
import { TtsClient } from "./lib/tts.js";
import { Player } from "./lib/player.js";
import { extractBook } from "./lib/pdf.js";
import { cleanPages, splitChunks } from "./lib/text.js";
import {
  listBooks,
  saveBook,
  getBook,
  deleteBook,
  saveProgress,
} from "./lib/storage.js";
import Uploader from "./components/Uploader.jsx";
import Library from "./components/Library.jsx";
import Reader from "./components/Reader.jsx";

export default function App() {
  const [books, setBooks] = useState([]);
  const [book, setBook] = useState(null);
  const [busy, setBusy] = useState("");
  const [voice, setVoice] = useState("af_heart");
  const [ttsStatus, setTtsStatus] = useState("idle");
  const [ttsProgress, setTtsProgress] = useState(0);
  const [playerState, setPlayerState] = useState(null);

  const ttsRef = useRef(null);
  const playerRef = useRef(null);

  useEffect(() => {
    const tts = new TtsClient();
    tts.onStatus((s) => setTtsStatus(s));
    tts.onProgress((p) => setTtsProgress(p));
    const player = new Player({ tts, onState: setPlayerState });
    ttsRef.current = tts;
    playerRef.current = player;
    listBooks().then(setBooks);
    return () => {
      player.dispose();
      tts.destroy();
    };
  }, []);

  // Persist playback position per chunk.
  useEffect(() => {
    if (book && playerState && playerState.total > 0) {
      saveProgress(book.id, playerState.index);
    }
  }, [book?.id, playerState?.index]);

  const openBook = async (id) => {
    const rec = await getBook(id);
    if (!rec) return;
    setBook(rec);
    playerRef.current.setSource({
      chunks: rec.chunks,
      voice: rec.voice || voice,
      startIndex: rec.position || 0,
    });
    warmUp();
  };

  const warmUp = () => {
    if (ttsRef.current.ready) {
      setTtsStatus("ready");
      return;
    }
    setTtsStatus("loading");
    ttsRef.current.init().then(
      () => setTtsStatus("ready"),
      () => setTtsStatus("error")
    );
  };

  const handleFile = async (file) => {
    setBusy("Extracting text…");
    try {
      const { pages, title, numPages } = await extractBook(file);
      setBusy("Cleaning text…");
      const paragraphs = cleanPages(pages);
      const text = paragraphs.join("\n\n");
      const chunks = splitChunks(text, 250);
      if (!chunks.length) throw new Error("No readable text found in this PDF.");
      const id = crypto.randomUUID();
      const rec = {
        id,
        title,
        numPages,
        text,
        chunks,
        voice,
        position: 0,
        createdAt: Date.now(),
      };
      setBusy("Saving…");
      await saveBook(rec);
      setBooks(await listBooks());
      setBusy("");
      await openBook(id);
    } catch (err) {
      setBusy("");
      alert(String(err?.message || err));
    }
  };

  const handleDelete = async (id) => {
    if (book?.id === id) {
      playerRef.current.stop();
      setBook(null);
    }
    await deleteBook(id);
    setBooks(await listBooks());
  };

  const back = () => {
    playerRef.current.stop();
    setBook(null);
    listBooks().then(setBooks);
  };

  const changeVoice = (v) => {
    setVoice(v);
    playerRef.current?.setVoice(v);
    if (book) {
      book.voice = v;
      saveBook(book);
    }
  };

  const statusText = useMemo(() => {
    if (ttsStatus === "loading")
      return ttsProgress > 0
        ? `Downloading voice model… ${Math.round(ttsProgress)}%`
        : "Loading voice model…";
    if (ttsStatus === "error") return "Voice model failed to load";
    return null;
  }, [ttsStatus, ttsProgress]);

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="logo">◉</span> Voice Engine
        </div>
        <div className="tagline">PDF → audiobook, narrated locally in your browser</div>
      </header>

      {book ? (
        <Reader
          book={book}
          player={playerRef.current}
          state={playerState}
          voice={voice}
          onChangeVoice={changeVoice}
          onBack={back}
          status={statusText}
        />
      ) : (
        <main className="library-view">
          <Uploader onFile={handleFile} busy={busy} />
          <Library books={books} onOpen={openBook} onDelete={handleDelete} />
        </main>
      )}
    </div>
  );
}
