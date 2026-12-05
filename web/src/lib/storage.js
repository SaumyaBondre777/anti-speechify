// IndexedDB persistence for the library and playback position.
const DB_NAME = "voice-engine";
const DB_VERSION = 1;
const STORE = "books";

function openDB() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(STORE)) {
        db.createObjectStore(STORE, { keyPath: "id" });
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

function tx(mode, fn) {
  return openDB().then(
    (db) =>
      new Promise((resolve, reject) => {
        const t = db.transaction(STORE, mode);
        const store = t.objectStore(STORE);
        const result = fn(store);
        t.oncomplete = () => resolve(result?.value);
        t.onerror = () => reject(t.error);
      })
  );
}

function reqValue(request) {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

export async function saveBook(book) {
  await tx("readwrite", (store) => store.put(book));
}

export async function getBook(id) {
  return tx("readonly", (store) => reqValue(store.get(id)));
}

export async function listBooks() {
  const all = await tx("readonly", (store) => reqValue(store.getAll()));
  return (all || [])
    .map((b) => ({
      id: b.id,
      title: b.title,
      numPages: b.numPages,
      total: b.chunks?.length || 0,
      position: b.position || 0,
      createdAt: b.createdAt,
    }))
    .sort((a, b) => (b.createdAt || 0) - (a.createdAt || 0));
}

export async function deleteBook(id) {
  await tx("readwrite", (store) => store.delete(id));
}

export async function saveProgress(id, index) {
  const book = await getBook(id);
  if (!book) return;
  book.position = index;
  await saveBook(book);
}
