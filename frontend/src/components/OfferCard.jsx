import { Link } from "react-router-dom";
import { money } from "./AdCard";
export default function OfferCard({
  deal,
  currentUser,
  onAccept,
  onReject,
  onCounter,
  onPay,
  busy = false,
}) {
  const receiver = deal.receiver_id === currentUser?.id;
  return (
    <article className="card">
      <div className="card-top">
        <span className={`pill ${deal.status}`}>{deal.status}</span>
        <span className="muted">{deal.ad_title || "Assignment"}</span>
      </div>
      <h3>{money(deal.amount_paise)}</h3>
      <p>{deal.scope}</p>
      {deal.deadline && (
        <p className="muted">
          Deadline: {new Date(deal.deadline).toLocaleDateString()}
        </p>
      )}
      <p className="muted">
        {deal.is_sender ? "Sent by you" : "Received by you"}
      </p>
      {currentUser?.role === "student" && deal.helper_id && (
        <div className="helper-offer-profile">
          <p>
            <strong>Availability:</strong>{" "}
            {deal.helper_availability === "available_now"
              ? "Available now"
              : deal.helper_availability === "available_this_week"
                ? "Available this week"
                : "Currently unavailable"}
          </p>
          <Link to={`/helpers/${deal.helper_id}`}>View helper profile</Link>
        </div>
      )}
      {deal.status === "payment_pending" && (
        <p className="muted">
          {currentUser?.role === "student"
            ? "Payment is required to finalize this offer."
            : "Waiting for the student to pay and finalize this offer."}
        </p>
      )}
      {deal.status === "pending" && receiver && (
        <div className="actions">
          <button
            className="btn"
            disabled={busy}
            onClick={() => onAccept(deal.id)}
          >
            {currentUser?.role === "student"
              ? "Accept & continue to payment"
              : "Accept offer"}
          </button>
          <button
            className="btn secondary"
            disabled={busy}
            onClick={() => onCounter(deal)}
          >
            Counter offer
          </button>
          <button
            className="btn danger"
            disabled={busy}
            onClick={() => onReject(deal.id)}
          >
            Reject
          </button>
        </div>
      )}
      {deal.status === "payment_pending" &&
        currentUser?.role === "student" &&
        onPay && (
          <div className="actions">
            <button className="btn" disabled={busy} onClick={() => onPay(deal)}>
              Pay to finalize
            </button>
          </div>
        )}
    </article>
  );
}
