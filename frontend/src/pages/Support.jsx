import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { errorMessage } from "../api";
import { money } from "../components/AdCard";
import { getDeals } from "../services/offers";
import {
  createSupportMessage,
  createSupportTicket,
  getSupportTicket,
  getSupportTickets,
} from "../services/support";

const initialForm = {
  category: "deal",
  subject: "",
  description: "",
};

export default function Support() {
  const [searchParams] = useSearchParams();
  const [deals, setDeals] = useState([]);
  const [tickets, setTickets] = useState([]);
  const [selectedTicket, setSelectedTicket] = useState(null);
  const [dealId, setDealId] = useState(searchParams.get("deal") || "");
  const [form, setForm] = useState(() => ({
    ...initialForm,
    category:
      searchParams.get("category") === "dispute" ? "dispute" : "deal",
  }));
  const [reply, setReply] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    Promise.all([getDeals(), getSupportTickets()])
      .then(([dealList, ticketList]) => {
        if (active) {
          setDeals(dealList);
          setTickets(ticketList);
          const ticketId = searchParams.get("ticket");
          if (ticketId) {
            const selected = ticketList.find(
              (ticket) => ticket.id === ticketId,
            );
            if (selected) setSelectedTicket(selected);
          }
        }
      })
      .catch((requestError) => {
        if (active) setError(errorMessage(requestError));
      });

    return () => {
      active = false;
    };
  }, []);

  function updateForm(event) {
    setForm({ ...form, [event.target.name]: event.target.value });
  }

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");

    try {
      const ticket = await createSupportTicket({
        ...form,
        subject: form.subject.trim(),
        description: form.description.trim(),
        deal_id: dealId || null,
      });
      setTickets((current) => [ticket, ...current]);
      setSelectedTicket(ticket);
      setForm(initialForm);
      setDealId("");
      setNotice(
        ticket.notification_status === "sent"
          ? `Your request was submitted and the support team was notified. Reference: ${ticket.id}`
          : `Your request was saved. The team can see it in the admin portal. Reference: ${ticket.id}`,
      );
    } catch (requestError) {
      setError(errorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  async function sendReply(event) {
    event.preventDefault();
    if (!selectedTicket || !reply.trim()) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const updated = await createSupportMessage(
        selectedTicket.id,
        reply.trim(),
      );
      setSelectedTicket(updated);
      setTickets((current) =>
        current.map((ticket) => (ticket.id === updated.id ? updated : ticket)),
      );
      setReply("");
      setNotice(
        updated.notification_status === "sent"
          ? "Your message was sent to the support team."
          : "Your message was saved in this case. Email notification is unavailable.",
      );
    } catch (requestError) {
      setError(errorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  function dealDescription(deal) {
    const amount =
      typeof deal.amount_paise === "number" ? money(deal.amount_paise) : "";
    return [deal.ad_title || "Assignment", amount, deal.status]
      .filter(Boolean)
      .join(" · ");
  }

  return (
    <main className="container page narrow">
      <span className="eyebrow">STUDYNEARBY SUPPORT</span>
      <h1>How can we help?</h1>
      <p className="muted">
        Report an issue or suggest a change to StudyNearby. You can track your
        support cases and continue the conversation below.
      </p>

      <form className="panel form" onSubmit={submit}>
        <label>
          Request type
          <select
            name="category"
            value={form.category}
            onChange={updateForm}
            required
          >
            <option value="deal">Deal complaint</option>
            <option value="payment">Payment issue</option>
            <option value="dispute">Assignment dispute (pause payout)</option>
            <option value="account">Account issue</option>
            <option value="safety">Safety concern</option>
            <option value="feature_request">Suggest a site change</option>
            <option value="other">Other</option>
          </select>
        </label>

        <label>
          Related deal{form.category === "dispute" ? "" : " (optional)"}
          <select
            value={dealId}
            onChange={(event) => setDealId(event.target.value)}
            required={form.category === "dispute"}
          >
            <option value="">Not related to a specific deal</option>
            {deals.map((deal) => (
              <option value={deal.id} key={deal.id}>
                {dealDescription(deal)}
              </option>
            ))}
          </select>
        </label>
        {form.category === "dispute" && (
          <p className="muted">
            Opening a dispute pauses the helper payout until the support team
            resolves this case.
          </p>
        )}

        <label>
          {form.category === "feature_request"
            ? "Change title"
            : "Subject"}
          <input
            name="subject"
            minLength="5"
            maxLength="150"
            required
            value={form.subject}
            onChange={updateForm}
            placeholder={
              form.category === "feature_request"
                ? "What would you like us to improve?"
                : "Briefly describe the issue"
            }
          />
        </label>

        <label>
          {form.category === "feature_request"
            ? "Describe the change"
            : "Details"}
          <textarea
            name="description"
            minLength="10"
            maxLength="3000"
            rows="5"
            required
            value={form.description}
            onChange={updateForm}
            placeholder={
              form.category === "feature_request"
                ? "Tell us what you need, how it would help, and where you expected to find it."
                : "Tell us what happened and what help you need."
            }
          />
        </label>

        {error && <p className="error">{error}</p>}
        {notice && <p className="success">{notice}</p>}
        <button className="btn" disabled={busy}>
          {busy
            ? "Submitting…"
            : form.category === "feature_request"
              ? "Submit suggestion"
              : "Submit request"}
        </button>
      </form>

      <section className="support-tickets">
        <h2>Your support requests</h2>
        {tickets.length === 0 ? (
          <p className="empty">You have not submitted any support requests.</p>
        ) : (
          <div className="grid support-ticket-grid">
            {tickets.map((ticket) => {
              const deal = deals.find((item) => item.id === ticket.deal_id);
              return (
                <article className="card" key={ticket.id}>
                  <div className="card-top">
                    <span className="pill">{ticket.status}</span>
                    <span className="muted">
                      {new Date(ticket.created_at).toLocaleDateString()}
                    </span>
                  </div>
                  <h3>{ticket.subject}</h3>
                  <p className="muted">
                    {ticket.category}
                    {deal ? ` · ${deal.ad_title || "Related deal"}` : ""}
                  </p>
                  <p>{ticket.description}</p>
                  <small className="muted">Reference: {ticket.id}</small>
                  <button
                    className="btn secondary"
                    onClick={() => setSelectedTicket(ticket)}
                  >
                    Open case conversation
                  </button>
                </article>
              );
            })}
          </div>
        )}
      </section>

      {selectedTicket && (
        <section className="card support-conversation">
          <div className="card-top">
            <div>
              <span className="eyebrow">CASE CONVERSATION</span>
              <h2>{selectedTicket.subject}</h2>
            </div>
            <span className="pill">
              {selectedTicket.status.replace("_", " ")}
            </span>
          </div>
          <small className="muted">Reference: {selectedTicket.id}</small>
          <div className="support-thread" aria-live="polite">
            {(selectedTicket.messages?.length
              ? selectedTicket.messages
              : [
                  {
                    sender_name: "You",
                    sender_role: "student",
                    body: selectedTicket.description,
                    created_at: selectedTicket.created_at,
                  },
                ]
            ).map((message, index) => (
              <div
                className={`support-message${message.sender_role === "support" ? " from-support" : ""}`}
                key={`${message.created_at}-${index}`}
              >
                <div className="card-top">
                  <strong>
                    {message.sender_role === "support" ? "Support team" : "You"}
                  </strong>
                  <small>{new Date(message.created_at).toLocaleString()}</small>
                </div>
                <p>{message.body}</p>
              </div>
            ))}
          </div>
          {selectedTicket.status === "resolved" ? (
            <p className="muted">
              This request has been resolved. Submit a new request if you need
              more help.
            </p>
          ) : (
            <form className="form" onSubmit={sendReply}>
              <label>
                Reply in this case
                <textarea
                  rows="4"
                  maxLength="5000"
                  value={reply}
                  onChange={(event) => setReply(event.target.value)}
                  required
                />
              </label>
              <button className="btn" disabled={busy || !reply.trim()}>
                {busy ? "Sending…" : "Send reply"}
              </button>
            </form>
          )}
          {selectedTicket.notification_status === "failed" && (
            <p className="muted">
              Email notification failed, but your case message is saved.
            </p>
          )}
        </section>
      )}
    </main>
  );
}
