import test from "node:test";
import assert from "node:assert/strict";
import { splitChunks, isPageNumber, cleanPages } from "./text.js";

test("splitChunks splits sentences up to maxChars", () => {
  assert.deepEqual(
    splitChunks("One sentence here. Two sentence here. Three!", 20),
    ["One sentence here.", "Two sentence here.", "Three!"]
  );
});

test("splitChunks treats newlines as breaks", () => {
  assert.deepEqual(splitChunks("A line\nAnother line.", 100), [
    "A line Another line.",
  ]);
});

test("splitChunks rejects tiny maxChars and empty text", () => {
  assert.throws(() => splitChunks("text", 5));
  assert.deepEqual(splitChunks("   ", 100), []);
});

test("isPageNumber matches arabic and roman numerals", () => {
  for (const s of ["12", "Page 12", "- 7 -", "iv", "xii"]) {
    assert.equal(isPageNumber(s), true, s);
  }
  for (const s of ["Chapter 12", "hello", "12 apples"]) {
    assert.equal(isPageNumber(s), false, s);
  }
});

test("cleanPages removes repeated headers, footers and page numbers", () => {
  const mkPage = (n, bodyLines) => ({
    pageHeight: 100,
    lines: [
      { text: "THE GREAT BOOK", y: 2, height: 4 }, // header
      ...bodyLines.map((t, i) => ({ text: t, y: 20 + i * 10, height: 4 })),
      { text: String(n), y: 97, height: 4 }, // page number
    ],
  });
  const pages = [
    mkPage(1, ["First body paragraph."]),
    mkPage(2, ["Second body paragraph."]),
    mkPage(3, ["Third body paragraph."]),
    mkPage(4, ["Fourth body paragraph."]),
  ];
  const paragraphs = cleanPages(pages);
  const joined = paragraphs.join(" ");
  assert.ok(!joined.includes("THE GREAT BOOK"), "header should be removed");
  assert.ok(!/\b[0-9]\b/.test(joined), "page numbers should be removed");
  assert.ok(joined.includes("First body paragraph."));
  assert.ok(joined.includes("Fourth body paragraph."));
});

test("cleanPages keeps a one-off margin line", () => {
  const pages = [
    { pageHeight: 100, lines: [{ text: "Title Page", y: 2, height: 4 }] },
    { pageHeight: 100, lines: [{ text: "Body text here.", y: 50, height: 4 }] },
  ];
  const joined = cleanPages(pages).join(" ");
  assert.ok(joined.includes("Title Page"));
});
