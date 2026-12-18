import { useEffect, useState } from "react";
import { Link, useParams, useNavigate } from "react-router-dom";
import api, { errorMessage } from "../api";
import { money } from "../components/AdCard";
import PrivateAttachment from "../components/PrivateAttachment";
export default function AdDetails({ user }) {
  const { id } = useParams(),
    nav = useNavigate();
  const [ad, setAd] = useState(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [payoutStatus, setPayoutStatus] = useState(null);
  useEffect(() => {
    api
      .get(`/ads/${id}`)
      .then((r) => setAd(r.data))
      .catch((e) => setError(errorMessage(e)));
  }, [id]);
  useEffect(() => {
    if (user.role !== "helper") return;
    api
      .get("/payout-onboarding")
      .then(({ data }) => setPayoutStatus(data))
      .catch(() => setPayoutStatus({ status: "unavailable" }));
  }, [user.role]);
  async function contact() {
    if (payoutStatus?.can_chat !== true) return;
    setBusy(true);
    try {
      const { data } = await api.post("/conversations", null, {
        params: { ad_id: id },
      });
      nav(`/messages?conversation=${data.id}`);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  if (error && !ad)
    return (
      <main className="container page">
        <p className="error">{error}</p>
      </main>
    );
  if (!ad) return <main className="container page">Loading assignment…</main>;
  const owner = ad.student_id === user.id;
  return (
    <main className="container page narrow">
      <button className="back" onClick={() => nav(-1)}>
        ← Back
      </button>
      <article className="panel detail">
        <span className="pill">{ad.category}</span>
        <h1>{ad.title}</h1>
        <p className="muted">
          {ad.city}
          {ad.locality ? ` · ${ad.locality}` : ""} · {ad.status}
        </p>
        <p className="detail-description">{ad.description}</p>
        {ad.attachments?.length > 0 && (
          <section className="ad-attachments">
            <h2>Assignment attachments</h2>
            <div className="attachment-list">
              {ad.attachments.map((attachment) => (
                <PrivateAttachment
                  key={attachment.id}
                  url={`/ads/${ad.id}/attachments/${attachment.id}`}
                  filename={attachment.filename}
                  contentType={attachment.content_type}
                  size={attachment.size}
                />
              ))}
            </div>
          </section>
        )}
        <div className="detail-stats">
          <div>
            <small>Budget minimum</small>
            <b>{money(ad.budget_min_paise)}</b>
          </div>
          <div>
            <small>Budget maximum</small>
            <b>{money(ad.budget_max_paise)}</b>
          </div>
          <div>
            <small>Views</small>
            <b>{ad.views}</b>
          </div>
        </div>
        {ad.deadline && (
          <p>
            <b>Deadline:</b> {new Date(ad.deadline).toLocaleDateString()}
          </p>
        )}
        {error && <p className="error">{error}</p>}
        {!owner && user.role === "helper" && ad.status === "open" && (
          payoutStatus?.can_chat === true ? (
            <>
              {["mock_mode", "test_mode"].includes(payoutStatus.status) && (
                <p className="warning">
                  {payoutStatus.status === "test_mode"
                    ? "Razorpay Test Mode lets you contact this student and send a test offer. Payments appear in the Test Mode dashboard, but no real money moves. Complete Route onboarding before live payouts."
                    : "Mock mode lets you contact this student and send a test offer. Complete PAN, mobile, beneficiary name, bank account number, and IFSC when live Razorpay payouts are available. Mock payments do not transfer real money."}
                </p>
              )}
              <button className="btn" disabled={busy} onClick={contact}>
                {busy ? "Opening chat…" : "Contact student / discuss"}
              </button>
            </>
          ) : (
            <div className="panel">
              <p className="muted">
                {payoutStatus?.status === "unavailable"
                  ? "Razorpay Route must be configured before payout setup can be submitted."
                  : "Submit your payout details in your profile before contacting students."}
              </p>
              <Link className="btn" to="/profile">
                Open payout setup
              </Link>
            </div>
          )
        )}
        {owner && (
          <p className="hint">
            This is your advertisement. Manage it from My Ads.
          </p>
        )}
      </article>
    </main>
  );
}
