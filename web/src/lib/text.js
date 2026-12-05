// Pure text helpers: chunking + cleaning. No DOM, safe to unit test in Node.

// Split text into sentence groups of at most maxChars characters.
// Newlines break sentences. A single long sentence stays whole.
export function splitChunks(text, maxChars = 250) {
  if (!Number.isInteger(maxChars) || maxChars < 20) {
    throw new Error("maxChars must be an integer of at least 20.");
  }
  const cleaned = String(text).trim();
  if (!cleaned) return [];
  const sentences = cleaned.split(/(?<=[.!?;:])\s+|\n+/);
  const chunks = [];
  let current = "";
  for (const raw of sentences) {
    const s = raw.trim();
    if (!s) continue;
    if (current && current.length + 1 + s.length > maxChars) {
      chunks.push(current);
      current = s;
    } else {
      current = (current + " " + s).trim();
    }
  }
  if (current) chunks.push(current);
  return chunks;
}

const PAGE_NUMBER_RE =
  /^(?:page\s*)?[-–—]?\s*(\d{1,4}|[ivxlcdm]{1,7})\s*[-–—]?$/i;

export function isPageNumber(line) {
  return PAGE_NUMBER_RE.test(String(line).trim());
}

function normalizeForRepeat(line) {
  return String(line)
    .toLowerCase()
    .replace(/\d+/g, "#")
    .replace(/\s+/g, " ")
    .trim();
}

// Given all pages of {lines:[{text,y,height}], pageHeight}, remove lines that
// are repeated headers/footers (top/bottom margin lines seen across pages) and
// standalone page numbers. Returns an array of clean paragraph strings.
export function cleanPages(pages, { marginRatio = 0.08, repeatRatio = 0.3 } = {}) {
  const total = pages.length;
  const counts = new Map();
  const inMargin = (line, page) => {
    const top = page.pageHeight * marginRatio;
    const bottom = page.pageHeight * (1 - marginRatio);
    return line.y <= top || line.y >= bottom;
  };

  // First pass: count normalized margin lines across pages.
  for (const page of pages) {
    const seen = new Set();
    for (const line of page.lines) {
      if (!inMargin(line, page)) continue;
      const key = normalizeForRepeat(line.text);
      if (!key || seen.has(key)) continue;
      seen.add(key);
      counts.set(key, (counts.get(key) || 0) + 1);
    }
  }

  const isRepeated = (line, page) => {
    if (!inMargin(line, page)) return false;
    const key = normalizeForRepeat(line.text);
    return (counts.get(key) || 0) >= Math.max(2, total * repeatRatio);
  };

  // Second pass: keep body lines, and margin lines that are not repeated.
  const paragraphs = [];
  let buffer = [];
  const flush = () => {
    if (buffer.length) {
      paragraphs.push(joinLines(buffer));
      buffer = [];
    }
  };

  for (const page of pages) {
    for (const line of page.lines) {
      const t = line.text.trim();
      if (!t) {
        flush();
        continue;
      }
      if (isPageNumber(t)) continue;
      if (isRepeated(line, page)) continue;
      buffer.push(t);
    }
    flush(); // page boundary ends a paragraph
  }
  flush();
  return paragraphs.filter(Boolean);
}

// Join wrapped lines: merge hyphenated breaks, otherwise join with a space,
// and start a new paragraph after sentence-ending punctuation.
function joinLines(lines, maxChars = 250) {
  let out = "";
  for (const raw of lines) {
    let line = raw;
    if (out.endsWith("-")) {
      out = out.slice(0, -1) + line; // de-hyphenate wrapped word
      continue;
    }
    out = out ? out + " " + line : line;
  }
  return out.replace(/\s+/g, " ").trim();
}
