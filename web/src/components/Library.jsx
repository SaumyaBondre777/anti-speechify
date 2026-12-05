export default function Library({ books, onOpen, onDelete }) {
  if (!books.length) {
    return <p className="empty">Your audiobooks will appear here.</p>;
  }
  return (
    <section className="library">
      <h2>Your library</h2>
      <ul className="book-list">
        {books.map((b) => {
          const pct = b.total ? Math.round(((b.position || 0) / b.total) * 100) : 0;
          return (
            <li key={b.id} className="book-row">
              <button className="book-main" onClick={() => onOpen(b.id)}>
                <span className="book-title">{b.title}</span>
                <span className="book-meta">
                  {b.numPages ? `${b.numPages} pages · ` : ""}
                  {b.total} chunks · {pct}% played
                </span>
                <span className="book-progress">
                  <span style={{ width: `${pct}%` }} />
                </span>
              </button>
              <button
                className="book-del"
                title="Delete"
                onClick={() => {
                  if (confirm(`Delete "${b.title}"?`)) onDelete(b.id);
                }}
              >
                ✕
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
