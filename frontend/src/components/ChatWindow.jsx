import { Fragment, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { errorMessage } from "../api";
import {
  chatSocketUrl,
  getConversation,
  getMessages,
  markRead,
  uploadChatAttachment,
} from "../services/chat";
import {
  acceptDeal,
  counterOffer,
  createOffer,
  getDeals,
  rejectDeal,
} from "../services/offers";
import OfferCard from "./OfferCard";
import PrivateAttachment from "./PrivateAttachment";

export default function ChatWindow({
  conversationId,
  user,
  onConversationUpdate,
}) {
  const [messages, setMessages] = useState([]),
    [content, setContent] = useState(""),
    [error, setError] = useState("");
  const [firstUnreadMessageId, setFirstUnreadMessageId] = useState(null);
  const [connected, setConnected] = useState(false);
  const [uploading, setUploading] = useState(false);
  const socketRef = useRef(null);
  const bottom = useRef(null);
  const unreadDivider = useRef(null);
  const fileInput = useRef(null);
  const [conversation, setConversation] = useState(null),
    [deals, setDeals] = useState([]);
  const [offerAmount, setOfferAmount] = useState(""),
    [offerScope, setOfferScope] = useState(""),
    [offerDeadline, setOfferDeadline] = useState("");
  const [offerFormOpen, setOfferFormOpen] = useState(false),
    [dealBusy, setDealBusy] = useState(false);
  const [dealError, setDealError] = useState(""),
    [dealNotice, setDealNotice] = useState("");
  useEffect(() => {
    let alive = true;
    let socket;
    setMessages([]);
    setFirstUnreadMessageId(null);
    function markConversationRead() {
      markRead(conversationId)
        .then(() => {
          if (alive) onConversationUpdate?.();
        })
        .catch((e) => {
          if (alive) setError(errorMessage(e));
        });
    }

    getMessages(conversationId)
      .then((data) => {
        if (alive) {
          const loadedMessages = data.messages || [];
          const firstUnreadMessage = loadedMessages.find(
            (message) => message.sender_id !== user?.id && !message.is_read,
          );
          setFirstUnreadMessageId(firstUnreadMessage?.id || null);
          setMessages(loadedMessages);
          markConversationRead();
        }
      })
      .catch((e) =>
        setError(e.response?.data?.detail || "Could not load chat."),
      );
    try {
      socket = new WebSocket(chatSocketUrl(conversationId));
      socketRef.current = socket;
      socket.onopen = () => setConnected(true);
      socket.onmessage = (event) => {
        const msg = JSON.parse(event.data);
        if (msg.type === "chat_message")
          setMessages((prev) =>
            prev.some((x) => x.id === msg.id) ? prev : [...prev, msg],
          );
        if (msg.type === "chat_message" && msg.sender_id !== user?.id) {
          if (msg.message_type === "offer") {
            setFirstUnreadMessageId((current) => current || msg.id);
            onConversationUpdate?.();
          } else {
            markConversationRead();
          }
        } else if (msg.type === "chat_message") {
          onConversationUpdate?.();
        }
        if (
          msg.type === "notification" &&
          msg.data?.data?.conversation_id &&
          msg.data.data.conversation_id !== conversationId
        ) {
          onConversationUpdate?.();
        }
        if (msg.type === "moderation_error" || msg.type === "error")
          setError(msg.message);
      };
      socket.onclose = () => setConnected(false);
      socket.onerror = () => setConnected(false);
    } catch {
      setConnected(false);
    }
    return () => {
      alive = false;
      socket?.close();
    };
  }, [conversationId, onConversationUpdate, user?.id]);
  useEffect(() => {
    if (!firstUnreadMessageId) {
      bottom.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [messages, firstUnreadMessageId]);
  useEffect(() => {
    if (firstUnreadMessageId) {
      unreadDivider.current?.scrollIntoView({
        behavior: "smooth",
        block: "center",
      });
    }
  }, [firstUnreadMessageId]);
  useEffect(() => {
    let alive = true;
    setConversation(null);
    setDeals([]);
    async function refreshDeals() {
      try {
        const data = await getDeals();
        if (alive) {
          setDeals(
            data.filter((deal) => deal.conversation_id === conversationId),
          );
          setDealError("");
        }
      } catch (e) {
        if (alive) setDealError(errorMessage(e));
      }
    }
    getConversation(conversationId)
      .then((data) => {
        if (alive) setConversation(data);
      })
      .catch((e) => {
        if (alive) setDealError(errorMessage(e));
      });
    refreshDeals();
    const timer = window.setInterval(refreshDeals, 10000);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, [conversationId]);
  async function reloadDeals() {
    const data = await getDeals();
    setDeals(data.filter((deal) => deal.conversation_id === conversationId));
  }
  async function markDealAsRead() {
    try {
      await markRead(conversationId);
      onConversationUpdate?.();
    } catch (e) {
      setError(errorMessage(e));
    }
  }
  async function sendOffer(e) {
    e.preventDefault();
    setDealBusy(true);
    setDealError("");
    setDealNotice("");
    try {
      await createOffer(conversationId, {
        amount_rupees: offerAmount,
        scope: offerScope,
        deadline: offerDeadline || null,
      });
      await reloadDeals();
      setOfferAmount("");
      setOfferScope("");
      setOfferDeadline("");
      setOfferFormOpen(false);
      setDealNotice(
        "Offer sent. The other participant can accept, reject, or counter it.",
      );
    } catch (e) {
      setDealError(errorMessage(e));
    } finally {
      setDealBusy(false);
    }
  }
  async function acceptOffer(id) {
    setDealBusy(true);
    setDealError("");
    setDealNotice("");
    try {
      const result = await acceptDeal(id);
      await markDealAsRead();
      await reloadDeals();
      setDealNotice(
        result.message || "Payment is required to finalize this offer.",
      );
    } catch (e) {
      setDealError(errorMessage(e));
    } finally {
      setDealBusy(false);
    }
  }
  async function counterOfferAction(deal) {
    const amount = window.prompt("Enter your counter-offer amount in rupees:");
    if (
      amount === null ||
      !amount.trim() ||
      !Number.isFinite(Number(amount)) ||
      Number(amount) <= 0
    )
      return;
    const scope = window.prompt("Describe the work scope:", deal.scope);
    if (scope === null || !scope.trim()) return;
    setDealBusy(true);
    setDealError("");
    setDealNotice("");
    try {
      await counterOffer(deal.id, {
        amount_rupees: amount,
        scope: scope.trim(),
        deadline: null,
      });
      await markDealAsRead();
      await reloadDeals();
      setDealNotice(
        "Counter-offer sent. The other participant can accept or counter it.",
      );
    } catch (e) {
      setDealError(errorMessage(e));
    } finally {
      setDealBusy(false);
    }
  }
  async function rejectOffer(id) {
    setDealBusy(true);
    setDealError("");
    setDealNotice("");
    try {
      await rejectDeal(id);
      await markDealAsRead();
      await reloadDeals();
      setDealNotice("Offer rejected.");
    } catch (e) {
      setDealError(errorMessage(e));
    } finally {
      setDealBusy(false);
    }
  }
  function send(e) {
    e.preventDefault();
    setError("");
    const text = content.trim();
    if (!text) return;
    if (socketRef.current?.readyState !== WebSocket.OPEN) {
      setError("Chat connection is unavailable. Refresh and try again.");
      return;
    }
    socketRef.current.send(JSON.stringify({ type: "text", content: text }));
    setContent("");
  }
  async function uploadAttachment(e) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;

    setUploading(true);
    setError("");
    try {
      const message = await uploadChatAttachment(conversationId, file);
      setMessages((prev) =>
        prev.some((item) => item.id === message.id) ? prev : [...prev, message],
      );
      onConversationUpdate?.();
    } catch (uploadError) {
      setError(errorMessage(uploadError));
    } finally {
      setUploading(false);
    }
  }
  const hasPendingDeal = deals.some(
    (deal) => deal.status === "pending" || deal.status === "payment_pending",
  );
  const hasAcceptedDeal = deals.some((deal) => deal.status === "accepted");
  const hasPaymentPendingDeal = deals.some(
    (deal) => deal.status === "payment_pending",
  );
  const canSendOffer =
    ["helper", "student"].includes(user?.role) &&
    conversation?.status === "active" &&
    !hasPendingDeal &&
    !hasAcceptedDeal;
  return (
    <section className="chat-window">
      <div className="chat-heading">
        <div>
          <h2>Assignment discussion</h2>
          <small className={connected ? "online" : "muted"}>
            {connected ? "Live connection" : "Connecting…"}
          </small>
        </div>
        {user?.role === "student" && conversation?.helper_id && (
          <Link
            className="btn secondary small"
            to={`/helpers/${conversation.helper_id}`}
          >
            View helper profile
          </Link>
        )}
      </div>
      <section className="deal-panel panel">
        <div className="section-head">
          <div>
            <b>Deal terms</b>
            <p className="muted">
              Negotiate the amount, scope, and deadline here.
            </p>
          </div>
          {canSendOffer && !offerFormOpen && (
            <button
              className="btn small"
              onClick={() => setOfferFormOpen(true)}
            >
              Send deal offer
            </button>
          )}
        </div>
        {offerFormOpen && (
          <form className="form" onSubmit={sendOffer}>
            <div className="form-grid">
              <label>
                Amount (₹)
                <input
                  type="number"
                  min="1"
                  max="100000"
                  step="1"
                  required
                  value={offerAmount}
                  onChange={(e) => setOfferAmount(e.target.value)}
                />
              </label>
              <label>
                Deadline (optional)
                <input
                  type="date"
                  value={offerDeadline}
                  onChange={(e) => setOfferDeadline(e.target.value)}
                />
              </label>
            </div>
            <label>
              Work scope
              <textarea
                minLength="5"
                maxLength="2000"
                rows="3"
                required
                value={offerScope}
                onChange={(e) => setOfferScope(e.target.value)}
                placeholder="Describe the work and deliverables."
              />
            </label>
            <div className="actions">
              <button className="btn" disabled={dealBusy}>
                {dealBusy ? "Sending…" : "Send offer"}
              </button>
              <button
                type="button"
                className="btn secondary"
                disabled={dealBusy}
                onClick={() => setOfferFormOpen(false)}
              >
                Cancel
              </button>
            </div>
          </form>
        )}
        {dealError && <p className="error">{dealError}</p>}
        {dealNotice && <p className="success">{dealNotice}</p>}
        {deals.length > 0 ? (
          <div className="deal-list">
            {deals.map((deal) => (
              <OfferCard
                key={deal.id}
                deal={deal}
                currentUser={user}
                busy={dealBusy}
                onAccept={acceptOffer}
                onCounter={counterOfferAction}
                onReject={rejectOffer}
              />
            ))}
          </div>
        ) : (
          <p className="muted">
            Either participant can send the first offer. The receiver can
            accept, reject, or counter it.
          </p>
        )}
        {(hasAcceptedDeal || hasPaymentPendingDeal) &&
          user?.role === "student" && (
            <Link className="btn secondary" to="/orders">
              {hasPaymentPendingDeal
                ? "Pay to finalize offer"
                : "View order and payment"}
            </Link>
          )}
      </section>
      <div className="chat-messages">
        {messages.map((m) => (
          <Fragment key={m.id}>
            {m.id === firstUnreadMessageId && (
              <div className="unread-divider" ref={unreadDivider}>
                <span>Unread messages</span>
              </div>
            )}
            <div className={`bubble ${m.sender_id === user?.id ? "mine" : ""}`}>
              {m.message_type === "attachment" && m.attachment ? (
                <PrivateAttachment
                  url={`/conversations/${conversationId}/messages/${m.id}/attachment`}
                  filename={m.attachment.filename}
                  contentType={m.attachment.content_type}
                  size={m.attachment.size}
                />
              ) : (
                <p>{m.content}</p>
              )}
              <small>
                {m.created_at ? new Date(m.created_at).toLocaleString() : ""}
              </small>
            </div>
          </Fragment>
        ))}
        <div ref={bottom} />
      </div>
      {error && <p className="error">{error}</p>}
      <form className="chat-compose" onSubmit={send}>
        <input
          ref={fileInput}
          type="file"
          accept=".pdf,.docx,.jpg,.jpeg,.png"
          onChange={uploadAttachment}
          hidden
        />
        <button
          type="button"
          className="btn secondary"
          disabled={!connected || uploading}
          onClick={() => fileInput.current?.click()}
        >
          {uploading ? "Uploading…" : "Attach file"}
        </button>
        <input
          value={content}
          onChange={(e) => setContent(e.target.value)}
          maxLength={2000}
          placeholder="Write a message…"
          disabled={!connected}
        />
        <button className="btn" disabled={!connected || !content.trim()}>
          Send
        </button>
      </form>
      <p className="hint">
        Contact details are filtered by the backend moderation service.
      </p>
    </section>
  );
}
