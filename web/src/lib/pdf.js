// PDF text extraction in the browser using pdfjs-dist.
// Produces pages of lines with positions so text.js can strip headers/footers.
import * as pdfjsLib from "pdfjs-dist";
import workerUrl from "pdfjs-dist/build/pdf.worker.min.mjs?url";

pdfjsLib.GlobalWorkerOptions.workerSrc = workerUrl;

function groupLines(items, viewportHeight) {
  // Bucket text items into lines by their vertical position (top-down).
  const buckets = new Map();
  for (const item of items) {
    const str = item.str;
    if (!str || !str.trim()) continue;
    const x = item.transform[4];
    const yTop = viewportHeight - item.transform[5];
    const key = Math.round(yTop / 3); // ~3pt tolerance
    let bucket = buckets.get(key);
    if (!bucket) {
      bucket = { y: yTop, height: item.height || 10, items: [] };
      buckets.set(key, bucket);
    }
    bucket.items.push({ x, str });
  }
  const lines = [...buckets.values()]
    .sort((a, b) => a.y - b.y)
    .map((b) => ({
      text: b.items
        .sort((p, q) => p.x - q.x)
        .map((p) => p.str)
        .join(" ")
        .replace(/\s+/g, " ")
        .trim(),
      y: b.y,
      height: b.height,
    }))
    .filter((l) => l.text);
  return lines;
}

export async function extractBook(file) {
  const data = new Uint8Array(await file.arrayBuffer());
  const pdf = await pdfjsLib.getDocument({ data }).promise;

  let title = file.name.replace(/\.pdf$/i, "");
  try {
    const meta = await pdf.getMetadata();
    if (meta?.info?.Title) title = String(meta.info.Title).trim() || title;
  } catch {
    // metadata is optional
  }

  const pages = [];
  let totalChars = 0;
  for (let i = 1; i <= pdf.numPages; i++) {
    const page = await pdf.getPage(i);
    const viewport = page.getViewport({ scale: 1 });
    const content = await page.getTextContent();
    const lines = groupLines(content.items, viewport.height);
    totalChars += lines.reduce((n, l) => n + l.text.length, 0);
    pages.push({ pageHeight: viewport.height, lines });
  }

  if (totalChars < 50) {
    throw new Error(
      "This PDF has no extractable text — it looks scanned. OCR is not supported yet."
    );
  }

  return { title, pages, numPages: pdf.numPages };
}
