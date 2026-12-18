import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import api, { errorMessage } from "../api";
import ChatSidebar from "../components/ChatSidebar";
import ChatWindow from "../components/ChatWindow";
export default function Messages({ user }) {
  const [conversations, setConversations] = useState([]),
    [params, setParams] = useSearchParams(),
    [error, setError] = useState(""),
    [chatBlocked, setChatBlocked] = useState(false);
  const conversationsRequest = useRef(0);
  const unreadCount = useRef(null);
  const selectedId = params.get("conversation");
  const refreshConversations = useCallback(async () => {
    const requestId = ++conversationsRequest.current;
    try {
      const { data } = await api.get("/conversations");
      if (requestId === conversationsRequest.current) {
        setConversations(data);
        setError("");
        const totalUnread = data.reduce(
          (total, conversation) =>
            total + (Number(conversation.unread_count) || 0),
          0,
        );
        if (unreadCount.current !== totalUnread) {
          unreadCount.current = totalUnread;
          window.dispatchEvent(new Event("studynearby:unread-count-refresh"));
        }
      }
      return data;
    } catch (e) {
      if (requestId === conversationsRequest.current) {
        setError(errorMessage(e));
        if (user.role === "helper" && e.response?.status === 403) {
          setChatBlocked(true);
        }
      }
      return null;
    }
  }, [user.role]);

  useEffect(() => {
    if (chatBlocked) return;
    let active = true;
    function refreshWhenVisible() {
      if (document.visibilityState === "visible") refreshConversations();
    }

    async function loadConversations() {
      const data = await refreshConversations();
      if (active && !selectedId && data?.length) {
        setParams({ conversation: data[0].id });
      }
    }

    loadConversations();
    const timer = window.setInterval(refreshConversations, 5000);
    window.addEventListener("focus", refreshConversations);
    document.addEventListener("visibilitychange", refreshWhenVisible);
    return () => {
      active = false;
      window.clearInterval(timer);
      window.removeEventListener("focus", refreshConversations);
      document.removeEventListener("visibilitychange", refreshWhenVisible);
    };
  }, [chatBlocked, refreshConversations, selectedId, setParams]);

  return (
    <main className="container page">
      <span className="eyebrow">PRIVATE DISCUSSIONS</span>
      <h1>Messages</h1>
      {error && (
        <>
          <p className="error">{error}</p>
          {user.role === "helper" && error.toLowerCase().includes("payout") && (
            <Link className="btn" to="/profile">
              Open payout setup
            </Link>
          )}
        </>
      )}
      <div className="messages-layout">
        <ChatSidebar conversations={conversations} selectedId={selectedId} />
        <div className="chat-area">
          {selectedId ? (
            <ChatWindow
              conversationId={selectedId}
              user={user}
              onConversationUpdate={refreshConversations}
            />
          ) : (
            <div className="empty">Select a conversation to view messages.</div>
          )}
        </div>
      </div>
    </main>
  );
}
