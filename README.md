# Anti-Speechify

A free, serverless web app that turns any text-based PDF into an audiobook with
realistic narration — then lets you listen with a Spotify-style player. The voice
model (Kokoro-82M) runs entirely in your browser. No accounts, no server, no cost.

## Run

```bash
cd web
npm install
npm run dev
```

See [`web/README.md`](web/README.md) for details.

## Repo layout

- `web/` — the web app (Vite + React + JSX, `kokoro-js`, `pdfjs-dist`).
- `web/DESIGN.md` — architecture and scope.
- `web/plan.md` — implementation plan and status.
- `done.md` — change log.
