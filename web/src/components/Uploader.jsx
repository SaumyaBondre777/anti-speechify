import { useRef, useState } from "react";

export default function Uploader({ onFile, busy }) {
  const inputRef = useRef(null);
  const [drag, setDrag] = useState(false);

  const pick = () => inputRef.current?.click();

  const accept = (file) => {
    if (!file) return;
    if (!/\.pdf$/i.test(file.name)) {
      alert("Please choose a PDF file.");
      return;
    }
    onFile(file);
  };

  const onDrop = (e) => {
    e.preventDefault();
    setDrag(false);
    accept(e.dataTransfer.files?.[0]);
  };

  return (
    <section
      className={`uploader${drag ? " drag" : ""}`}
      onClick={pick}
      onDragOver={(e) => {
        e.preventDefault();
        setDrag(true);
      }}
      onDragLeave={() => setDrag(false)}
      onDrop={onDrop}
    >
      <input
        ref={inputRef}
        type="file"
        accept="application/pdf,.pdf"
        hidden
        onChange={(e) => accept(e.target.files?.[0])}
      />
      <div className="uploader-icon">↑</div>
      <h2>{busy || "Drop a PDF to turn it into an audiobook"}</h2>
      <p>or click to choose a file — everything stays on your device</p>
      {busy && <div className="spinner" />}
    </section>
  );
}
