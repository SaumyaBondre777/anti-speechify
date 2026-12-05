import { useEffect, useRef, useState } from "react";

const VOICES = [
  ["af_heart", "Heart · US female (warm)"],
  ["af_bella", "Bella · US female"],
  ["af_nicole", "Nicole · US female"],
  ["am_michael", "Michael · US male"],
  ["am_fenrir", "Fenrir · US male"],
  ["bf_emma", "Emma · UK female"],
  ["bf_isabella", "Isabella · UK female"],
  ["bm_george", "George · UK male"],
  ["bm_lewis", "Lewis · UK male"],
];

export default function Reader({
  book,
  player,
  state,
  voice,
  onChangeVoice,
  onBack,
  status,
}) {
  const chunks = book.chunks || [];
  const index = state?.index ?? 0;
  const total = state?.total ?? chunks.length;
  const playing = state?.playing && !state?.paused;
  const [scrub, setScrub] = useState(null);
  const activeRef = useRef(null);

  useEffect(() => {
    activeRef.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [index]);

  if (!player) return null;

  const seekTo = (i) => {
    player.seek(i);
    setScrub(null);
  };

  const commitScrub = () => {
    if (scrub != null) {
      player.seek(scrub);
      setScrub(null);
    }
  };

  return (
    <main className="reader-view">
      <div className="reader-head">
        <button className="ghost" onClick={onBack}>
          ← Library
        </button>
        <div className="reader-title">{book.title}</div>
        <select
          className="voice-select"
          value={voice}
          onChange={(e) => onChangeVoice(e.target.value)}
          title="Narrator voice"
        >
          {VOICES.map(([id, label]) => (
            <option key={id} value={id}>
              {label}
            </option>
          ))}
        </select>
      </div>

      <div className="chunk-list">
        {chunks.map((text, i) => (
          <button
            key={i}
            ref={i === index ? activeRef : null}
            className={`chunk${i === index ? " active" : ""}`}
            onClick={() => seekTo(i)}
          >
            <span className="chunk-num">{i + 1}</span>
            <span className="chunk-text">{text}</span>
          </button>
        ))}
      </div>

      <div className="player-bar">
        <div className="now">
          <div className="now-title">{book.title}</div>
          <div className="now-status">
            {status ||
              (state?.error
                ? `Error: ${state.error}`
                : state?.generating
                ? "Generating audio…"
                : playing
                ? "Playing"
                : state?.paused
                ? "Paused"
                : "Ready")}
          </div>
        </div>

        <div className="transport">
          <button className="ctrl" onClick={() => player.prev()} title="Previous">
            ⏮
          </button>
          <button
            className="ctrl play"
            onClick={() => player.toggle()}
            title="Play / pause"
          >
            {playing ? "⏸" : "▶"}
          </button>
          <button className="ctrl" onClick={() => player.next()} title="Next">
            ⏭
          </button>
        </div>

        <div className="seek">
          <span className="t">{index + 1}</span>
          <input
            type="range"
            min={0}
            max={Math.max(0, total - 1)}
            value={scrub ?? index}
            onChange={(e) => setScrub(Number(e.target.value))}
            onPointerUp={commitScrub}
            onKeyUp={commitScrub}
          />
          <span className="t">{total}</span>
        </div>

        <div className="sliders">
          <label title="Speed">
            Speed
            <input
              type="range"
              min={0.5}
              max={2.5}
              step={0.05}
              value={state?.rate ?? 1}
              onChange={(e) => player.setRate(Number(e.target.value))}
            />
            <span className="val">{(state?.rate ?? 1).toFixed(2)}×</span>
          </label>
          <label title="Volume">
            Volume
            <input
              type="range"
              min={0}
              max={2}
              step={0.05}
              value={state?.volume ?? 1}
              onChange={(e) => player.setVolume(Number(e.target.value))}
            />
            <span className="val">{Math.round((state?.volume ?? 1) * 100)}%</span>
          </label>
        </div>
      </div>
    </main>
  );
}
