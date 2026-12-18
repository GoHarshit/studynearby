import { Link } from "react-router-dom";
export default function ChatSidebar({ conversations, selectedId }) {
  return (
    <aside className="chat-sidebar">
      <h2>Conversations</h2>
      {conversations.length === 0 && (
        <p className="muted">No conversations yet.</p>
      )}
      {conversations.map((c) => (
        <Link
          key={c.id}
          className={`conversation-item ${selectedId === c.id ? "selected" : ""}`}
          to={`/messages?conversation=${c.id}`}
        >
          <b>{c.ad_title || "Assignment"}</b>
          <span>{c.other_user_name || "Participant"}</span>
          <div className="conversation-preview">
            <small>{c.last_message || c.status}</small>
            {c.unread_count > 0 && (
              <span
                className="unread-badge"
                aria-label={`${c.unread_count} unread messages`}
              >
                {c.unread_count > 99 ? "99+" : c.unread_count}
              </span>
            )}
          </div>
        </Link>
      ))}
    </aside>
  );
}
