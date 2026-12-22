import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { errorMessage } from "../api";
import {
  getOrders,
  markDelivered,
  confirmCompletion,
  getDeals,
  acceptDeal,
  rejectDeal,
  counterOffer,
  checkoutOrder,
  rateHelper,
} from "../services/offers";
import OfferCard from "../components/OfferCard";
import { money } from "../components/AdCard";
import PrivateAttachment from "../components/PrivateAttachment";
export default function MyOrders({ user }) {
  const [orders, setOrders] = useState([]),
    [deals, setDeals] = useState([]),
    [deliveryFiles, setDeliveryFiles] = useState({}),
    [error, setError] = useState(""),
    [notice, setNotice] = useState(""),
    [tab, setTab] = useState("orders"),
    [ratingDrafts, setRatingDrafts] = useState({}),
    [ratingBusyOrderId, setRatingBusyOrderId] = useState("");
  async function load() {
    try {
      const [o, d] = await Promise.all([getOrders(), getDeals()]);
      setOrders(o);
      setDeals(d);
    } catch (e) {
      setError(errorMessage(e));
    }
  }
  useEffect(() => {
    load();
    const timer = window.setInterval(load, 10000);
    return () => window.clearInterval(timer);
  }, []);
  async function act(fn, id) {
    try {
      await fn(id);
      await load();
    } catch (e) {
      setError(errorMessage(e));
    }
  }
  async function checkout(id) {
    try {
      await checkoutOrder(id);
      await load();
    } catch (e) {
      setError(errorMessage(e));
    }
  }
  async function submitDelivery(orderId) {
    const file = deliveryFiles[orderId];
    if (!file) {
      setError("Choose the completed assignment file before submitting.");
      return;
    }
    const formData = new FormData();
    formData.append("file", file);
    try {
      await markDelivered(orderId, formData);
      setDeliveryFiles((current) => {
        const updated = { ...current };
        delete updated[orderId];
        return updated;
      });
      await load();
    } catch (e) {
      setError(errorMessage(e));
    }
  }
  async function accept(id) {
    try {
      const result = await acceptDeal(id);
      await load();
      setNotice(
        result.message || "Payment is required to finalize this offer.",
      );
    } catch (e) {
      setError(errorMessage(e));
    }
  }
  async function payDeal(deal) {
    const order = orders.find((item) => item.deal_id === deal.id);
    if (!order) {
      setError("Payment order not found. Refresh Orders and try again.");
      return;
    }
    await checkout(order.id);
  }
  async function counter(deal) {
    const amount = window.prompt("Enter counter amount in rupees:");
    if (!amount || !Number.isFinite(Number(amount)) || Number(amount) <= 0)
      return;
    const scope = window.prompt("Describe the work scope:", deal.scope);
    if (!scope) return;
    try {
      await counterOffer(deal.id, {
        amount_rupees: amount,
        scope,
        deadline: null,
      });
      await load();
    } catch (e) {
      setError(errorMessage(e));
    }
  }
  function updateRatingDraft(orderId, field, value) {
    setRatingDrafts((current) => ({
      ...current,
      [orderId]: { score: "", comment: "", ...current[orderId], [field]: value },
    }));
  }
  async function submitRating(event, order) {
    event.preventDefault();
    const draft = ratingDrafts[order.id] || {};
    setError("");
    setRatingBusyOrderId(order.id);
    try {
      await rateHelper(order.id, {
        score: Number(draft.score),
        comment: draft.comment || null,
      });
      setNotice("Thank you for rating your helper.");
      await load();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setRatingBusyOrderId("");
    }
  }
  return (
    <main className="container page">
      <span className="eyebrow">WORKSPACE</span>
      <h1>Deals & orders</h1>
      <div className="tabs">
        <button
          className={tab === "orders" ? "active" : ""}
          onClick={() => setTab("orders")}
        >
          Orders ({orders.length})
        </button>
        <button
          className={tab === "deals" ? "active" : ""}
          onClick={() => setTab("deals")}
        >
          Offers ({deals.length})
        </button>
      </div>
      {error && <p className="error">{error}</p>}
      {notice && <p className="success">{notice}</p>}
      {tab === "deals" ? (
        <div className="grid">
          {deals.map((d) => (
            <OfferCard
              key={d.id}
              deal={d}
              currentUser={user}
              onAccept={accept}
              onReject={(id) => act(rejectDeal, id)}
              onCounter={counter}
              onPay={payDeal}
            />
          ))}
        </div>
      ) : (
        <div className="grid">
          {orders.map((o) => (
            <article className="card" key={o.id}>
              <div className="card-top">
                <span className="pill">{o.status}</span>
                <span className="muted">
                  {o.payment_status === "captured"
                    ? "Payment captured"
                    : o.payment_status}
                </span>
              </div>
              <h3>{o.title || "Assignment order"}</h3>
              <p>{o.scope}</p>
              <h2>{money(o.amount_paise)}</h2>
              <Link className="btn secondary" to={`/helpers/${o.helper_id}`}>
                View helper profile
              </Link>
              {o.deadline && o.delivered_at && (
                <p className={o.late_delivery ? "warning" : "success"}>
                  {o.delay_days > 0
                    ? `Delivered ${o.delay_days} ${
                        o.delay_days === 1 ? "day" : "days"
                      } after the agreed deadline.`
                    : "Delivered by the agreed deadline."}
                </p>
              )}
              {o.helper_rating ? (
                <p className="muted">
                  {user.role === "student" ? "Your rating" : "Student rating"}:{" "}
                  {o.helper_rating.score}/5
                  {o.helper_rating.comment
                    ? ` · ${o.helper_rating.comment}`
                    : ""}
                </p>
              ) : (
                user.role === "student" &&
                o.status === "completed" && (
                  <form
                    className="form"
                    onSubmit={(event) => submitRating(event, o)}
                  >
                    <label>
                      Rate quality and timeliness
                      <select
                        required
                        value={ratingDrafts[o.id]?.score || ""}
                        onChange={(event) =>
                          updateRatingDraft(o.id, "score", event.target.value)
                        }
                      >
                        <option value="" disabled>
                          Choose a rating
                        </option>
                        {[5, 4, 3, 2, 1].map((score) => (
                          <option key={score} value={score}>
                            {score} / 5
                          </option>
                        ))}
                      </select>
                    </label>
                    <p className="muted">
                      Consider the work quality and whether it was delivered by
                      the agreed deadline.
                    </p>
                    <label>
                      Review (optional)
                      <textarea
                        maxLength="1000"
                        rows="3"
                        value={ratingDrafts[o.id]?.comment || ""}
                        onChange={(event) =>
                          updateRatingDraft(
                            o.id,
                            "comment",
                            event.target.value,
                          )
                        }
                      />
                    </label>
                    <button
                      className="btn"
                      disabled={ratingBusyOrderId === o.id}
                    >
                      {ratingBusyOrderId === o.id
                        ? "Submitting…"
                        : "Submit rating"}
                    </button>
                  </form>
                )
              )}
              <p className="muted">
                {user.role === "student" ? (
                  <>Payout: {money(o.amount_paise)}</>
                ) : (
                  <>
                    Commission: {money(o.commission_paise)} · Payout:{" "}
                    {money(o.helper_payout_paise)}
                  </>
                )}
              </p>
              {user.role === "student" && o.payment_status === "captured" && (
                <p className="success">
                  Payment is already recorded for this order. No further payment
                  is due.
                </p>
              )}
              {o.delivery_attachment && (
                <PrivateAttachment
                  url={`/marketplace/orders/${o.id}/delivery`}
                  filename={o.delivery_attachment.filename}
                  contentType={o.delivery_attachment.content_type}
                  size={o.delivery_attachment.size}
                />
              )}
              {o.dispute_status === "open" && (
                <p className="error">
                  A dispute is open. The helper payout is paused while support
                  reviews this case.
                </p>
              )}
              <div className="order-actions">
                {user.role === "student" &&
                  o.status === "awaiting_payment" &&
                  o.payment_status !== "captured" && (
                    <button className="btn" onClick={() => checkout(o.id)}>
                      Complete payment
                    </button>
                  )}
                {user.role === "helper" &&
                  ["paid", "in_progress"].includes(o.status) &&
                  ["captured", "paid"].includes(o.payment_status) && (
                    <>
                      <label>
                        Completed assignment file
                        <input
                          type="file"
                          accept=".pdf,.png,.jpg,.jpeg,.docx"
                          onChange={(event) =>
                            setDeliveryFiles({
                              ...deliveryFiles,
                              [o.id]: event.target.files?.[0] || null,
                            })
                          }
                          required
                        />
                      </label>
                      <button
                        className="btn"
                        disabled={!deliveryFiles[o.id]}
                        onClick={() => submitDelivery(o.id)}
                      >
                        Upload and submit
                      </button>
                    </>
                  )}
                {user.role === "student" &&
                  ["submitted", "delivered"].includes(o.status) &&
                  ["captured", "paid"].includes(o.payment_status) &&
                  o.dispute_status !== "open" && (
                    <button
                      className="btn"
                      onClick={() => act(confirmCompletion, o.id)}
                    >
                      Confirm completion
                    </button>
                  )}
                {user.role === "student" &&
                  ["captured", "paid"].includes(o.payment_status) &&
                  o.payout_status !== "released" &&
                  o.dispute_status !== "open" &&
                  ["paid", "in_progress", "submitted", "delivered"].includes(
                    o.status,
                  ) &&
                  o.deal_id && (
                    <Link
                      className="btn secondary"
                      to={`/support?deal=${encodeURIComponent(o.deal_id)}&category=dispute`}
                    >
                      Raise a dispute
                    </Link>
                  )}
                {o.deal_id && (
                  <Link
                    className="btn secondary"
                    to={`/support?deal=${encodeURIComponent(o.deal_id)}`}
                  >
                    Report an issue
                  </Link>
                )}
              </div>
            </article>
          ))}
        </div>
      )}
      {tab === "orders" && !orders.length && (
        <div className="empty">
          No orders yet. Accepted offers will appear here.
        </div>
      )}
      {tab === "deals" && !deals.length && (
        <div className="empty">No offers yet.</div>
      )}
    </main>
  );
}
