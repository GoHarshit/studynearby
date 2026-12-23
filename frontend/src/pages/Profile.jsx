import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api, { errorMessage } from "../api";
export default function Profile({ user, onLogout }) {
  const [profile, setProfile] = useState({
      bio: "",
      skills: "",
      experience: "",
      availability: "unavailable",
      portfolio: [],
      hourly_rate: "",
      rating_average: null,
      rating_count: 0,
    }),
    [payoutStatus, setPayoutStatus] = useState({ status: "loading" }),
    [payoutForm, setPayoutForm] = useState({
      pan: "",
      phone: "",
      beneficiary_name: "",
      account_number: "",
      ifsc: "",
      terms_accepted: false,
    }),
    [payoutBusy, setPayoutBusy] = useState(false),
    [error, setError] = useState(""),
    [message, setMessage] = useState("");
  useEffect(() => {
    api
      .get("/profiles/me")
      .then(({ data }) =>
        setProfile({
          bio: data.bio || "",
          skills: data.skills || "",
          experience: data.experience || "",
          availability: data.availability || "unavailable",
          portfolio: data.portfolio || [],
          hourly_rate: data.hourly_rate ?? "",
          rating_average: data.rating_average ?? null,
          rating_count: data.rating_count || 0,
        }),
      )
      .catch((e) => {
        if (e.response?.status !== 404) setError(errorMessage(e));
      });
  }, []);
  useEffect(() => {
    if (user.role !== "helper") return;
    api
      .get("/payout-onboarding")
      .then(({ data }) => setPayoutStatus(data))
      .catch((e) =>
        setPayoutStatus({ status: "error", message: errorMessage(e) }),
      );
  }, [user.role]);
  async function submit(e) {
    e.preventDefault();
    setError("");
    setMessage("");
    try {
      const payload = {
        bio: profile.bio || null,
        skills: user.role === "helper" ? profile.skills || null : null,
        experience:
          user.role === "helper" ? profile.experience || null : null,
        availability:
          user.role === "helper" ? profile.availability : null,
        portfolio: user.role === "helper" ? profile.portfolio : [],
        hourly_rate:
          user.role === "helper" && profile.hourly_rate !== ""
            ? Number(profile.hourly_rate)
            : null,
      };
      const { data } = await api.put("/profiles/me", payload);
      setProfile({ ...profile, ...data });
      setMessage("Profile saved.");
    } catch (e) {
      setError(errorMessage(e));
    }
  }
  function updatePortfolioItem(index, field, value) {
    setProfile((current) => ({
      ...current,
      portfolio: current.portfolio.map((item, itemIndex) =>
        itemIndex === index ? { ...item, [field]: value } : item,
      ),
    }));
  }
  async function submitPayoutDetails(e) {
    e.preventDefault();
    setError("");
    setPayoutBusy(true);
    try {
      const { data } = await api.post("/payout-onboarding", payoutForm);
      setPayoutStatus(data);
      setPayoutForm({
        pan: "",
        phone: "",
        beneficiary_name: "",
        account_number: "",
        ifsc: "",
        terms_accepted: false,
      });
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setPayoutBusy(false);
    }
  }
  async function refreshPayoutStatus() {
    setError("");
    setPayoutBusy(true);
    try {
      const { data } = await api.get("/payout-onboarding");
      setPayoutStatus(data);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setPayoutBusy(false);
    }
  }
  return (
    <main className="container page narrow">
      <span className="eyebrow">ACCOUNT</span>
      <h1>Your profile</h1>
      <section className="panel profile-summary">
        <h2>{user.full_name}</h2>
        <p>{user.email}</p>
        <p>
          {user.role} · {user.city}
          {user.locality ? ` · ${user.locality}` : ""}
        </p>
      </section>
      <form className="panel form" onSubmit={submit}>
        <h2>Public profile</h2>
        <label>
          Bio
          <textarea
            rows="4"
            maxLength="1000"
            value={profile.bio}
            onChange={(e) => setProfile({ ...profile, bio: e.target.value })}
          />
        </label>
        {user.role === "helper" && (
          <>
            <label>
              Skills
              <input
                maxLength="500"
                value={profile.skills}
                onChange={(e) =>
                  setProfile({ ...profile, skills: e.target.value })
                }
                placeholder="e.g. Maths, science models, craft"
              />
            </label>
            <label>
              Relevant experience
              <textarea
                rows="3"
                maxLength="1000"
                value={profile.experience}
                onChange={(e) =>
                  setProfile({ ...profile, experience: e.target.value })
                }
                placeholder="Describe your experience and relevant background."
              />
            </label>
            <label>
              Availability
              <select
                value={profile.availability}
                onChange={(e) =>
                  setProfile({ ...profile, availability: e.target.value })
                }
              >
                <option value="available_now">Available now</option>
                <option value="available_this_week">Available this week</option>
                <option value="unavailable">Currently unavailable</option>
              </select>
            </label>
            <div className="portfolio-editor">
              <div className="section-head">
                <div>
                  <h3>Portfolio</h3>
                  <p className="muted">
                    Add up to 10 public examples of relevant work.
                  </p>
                </div>
                <button
                  type="button"
                  className="btn secondary small"
                  disabled={profile.portfolio.length >= 10}
                  onClick={() =>
                    setProfile({
                      ...profile,
                      portfolio: [
                        ...profile.portfolio,
                        { title: "", url: "", description: "" },
                      ],
                    })
                  }
                >
                  Add example
                </button>
              </div>
              {profile.portfolio.map((item, index) => (
                <fieldset className="portfolio-item" key={index}>
                  <legend>Example {index + 1}</legend>
                  <label>
                    Title
                    <input
                      maxLength="100"
                      value={item.title}
                      onChange={(e) =>
                        updatePortfolioItem(index, "title", e.target.value)
                      }
                    />
                  </label>
                  <label>
                    Public URL
                    <input
                      type="url"
                      placeholder="https://example.com/your-work"
                      value={item.url}
                      onChange={(e) =>
                        updatePortfolioItem(index, "url", e.target.value)
                      }
                    />
                  </label>
                  <label>
                    Description (optional)
                    <textarea
                      rows="2"
                      maxLength="500"
                      value={item.description || ""}
                      onChange={(e) =>
                        updatePortfolioItem(
                          index,
                          "description",
                          e.target.value,
                        )
                      }
                    />
                  </label>
                  <button
                    type="button"
                    className="btn danger small"
                    onClick={() =>
                      setProfile({
                        ...profile,
                        portfolio: profile.portfolio.filter(
                          (_, itemIndex) => itemIndex !== index,
                        ),
                      })
                    }
                  >
                    Remove example
                  </button>
                </fieldset>
              ))}
            </div>
            <label>
              Hourly rate (₹)
              <input
                type="number"
                min="0"
                max="100000"
                value={profile.hourly_rate}
                onChange={(e) =>
                  setProfile({ ...profile, hourly_rate: e.target.value })
                }
              />
            </label>
          </>
        )}
        {error && <p className="error">{error}</p>}
        {message && <p className="success">{message}</p>}
        <button className="btn">Save profile</button>
      </form>
      {user.role === "helper" && (
        <section className="panel">
          <h2>Student ratings</h2>
          {profile.rating_count ? (
            <>
              <p>
                <strong>{profile.rating_average} / 5</strong> average from{" "}
                {profile.rating_count} completed{" "}
                {profile.rating_count === 1 ? "project" : "projects"}.
              </p>
              <Link className="btn secondary" to={`/helpers/${user.id}`}>
                View public profile and reviews
              </Link>
            </>
          ) : (
            <p className="muted">
              Your project ratings will appear here after students review
              completed work.
            </p>
          )}
        </section>
      )}
      {user.role === "helper" && (
        <section className="panel form">
          <h2>Helper payout setup</h2>
          <p className="muted">
            Razorpay verifies your payout details. PAN and bank details are sent
            to Razorpay for onboarding and are not stored by StudyNearby.
          </p>
          {payoutStatus?.status === "activated" ? (
            <p className="success">
              Payout setup is active. You can send offers.
            </p>
          ) : payoutStatus?.status === "loading" ? (
            <p className="muted">Checking payout setup…</p>
          ) : payoutStatus?.status === "mock_mode" ? (
            <p className="warning">
              Mock testing is enabled, so you can contact students and send test
              offers. Before real payouts are enabled, complete PAN, mobile,
              beneficiary name, bank account number, and IFSC in this section
              when Razorpay Route onboarding is available. Mock payments and
              payouts do not move real money.
            </p>
          ) : payoutStatus?.status === "test_mode" ? (
            <p className="warning">
              Razorpay Test Mode is enabled. Test payments will appear in your
              Razorpay dashboard, but no real money moves. Complete PAN, mobile,
              beneficiary name, bank account number, and IFSC through Route
              onboarding before enabling live payouts.
            </p>
          ) : payoutStatus?.status === "pending" ? (
            <>
              <p className="muted">
                Razorpay is verifying your payout details. You can chat with
                students now; offers are enabled after verification.
              </p>
              <button
                className="btn secondary"
                type="button"
                disabled={payoutBusy}
                onClick={refreshPayoutStatus}
              >
                {payoutBusy ? "Checking…" : "Refresh status"}
              </button>
              <p className="muted">
                If your details need correction, contact support.
              </p>
            </>
          ) : payoutStatus?.status === "unavailable" ? (
            <>
              <p className="error">
                {payoutStatus.message ||
                  "Payout onboarding is not configured on this server."}
              </p>
              <p className="muted">
                For your security, PAN and bank fields are only available when
                Razorpay Route is configured. Ask the site administrator to
                configure it, then check again here.
              </p>
              <button
                className="btn secondary"
                type="button"
                disabled={payoutBusy}
                onClick={refreshPayoutStatus}
              >
                {payoutBusy ? "Checking…" : "Check payout setup"}
              </button>
            </>
          ) : payoutStatus?.status === "not_started" ? (
            <form className="form" onSubmit={submitPayoutDetails}>
              <label>
                PAN
                <input
                  autoComplete="off"
                  maxLength="10"
                  pattern="[A-Za-z]{5}[0-9]{4}[A-Za-z]"
                  required
                  value={payoutForm.pan}
                  onChange={(e) =>
                    setPayoutForm({ ...payoutForm, pan: e.target.value })
                  }
                />
              </label>
              <label>
                Mobile number
                <input
                  type="tel"
                  autoComplete="tel"
                  pattern="[+]?[0-9]{8,15}"
                  required
                  value={payoutForm.phone}
                  onChange={(e) =>
                    setPayoutForm({ ...payoutForm, phone: e.target.value })
                  }
                />
              </label>
              <label>
                Beneficiary name (as on PAN and bank account)
                <input
                  autoComplete="name"
                  minLength="4"
                  maxLength="200"
                  required
                  value={payoutForm.beneficiary_name}
                  onChange={(e) =>
                    setPayoutForm({
                      ...payoutForm,
                      beneficiary_name: e.target.value,
                    })
                  }
                />
              </label>
              <label>
                Bank account number
                <input
                  inputMode="numeric"
                  autoComplete="off"
                  minLength="8"
                  maxLength="20"
                  pattern="[0-9]{8,20}"
                  required
                  value={payoutForm.account_number}
                  onChange={(e) =>
                    setPayoutForm({
                      ...payoutForm,
                      account_number: e.target.value,
                    })
                  }
                />
              </label>
              <label>
                IFSC
                <input
                  autoComplete="off"
                  maxLength="11"
                  pattern="[A-Za-z]{4}0[A-Za-z0-9]{6}"
                  required
                  value={payoutForm.ifsc}
                  onChange={(e) =>
                    setPayoutForm({ ...payoutForm, ifsc: e.target.value })
                  }
                />
              </label>
              <label className="check-row">
                <input
                  type="checkbox"
                  required
                  checked={payoutForm.terms_accepted}
                  onChange={(e) =>
                    setPayoutForm({
                      ...payoutForm,
                      terms_accepted: e.target.checked,
                    })
                  }
                />
                <span>
                  I authorize Razorpay Route onboarding and accept the{" "}
                  <a
                    href="https://razorpay.com/terms/"
                    target="_blank"
                    rel="noreferrer"
                  >
                    Razorpay terms
                  </a>
                  .
                </span>
              </label>
              <button className="btn" disabled={payoutBusy}>
                {payoutBusy ? "Submitting…" : "Submit payout details"}
              </button>
            </form>
          ) : (
            <>
              <p className="error">{payoutStatus?.message || error}</p>
              <button
                className="btn secondary"
                type="button"
                disabled={payoutBusy}
                onClick={refreshPayoutStatus}
              >
                {payoutBusy ? "Checking…" : "Try again"}
              </button>
            </>
          )}
        </section>
      )}
      <button className="btn danger logout" onClick={onLogout}>
        Log out
      </button>
    </main>
  );
}
