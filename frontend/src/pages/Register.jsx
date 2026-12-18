import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import api, { errorMessage } from "../api";
export default function Register({ onAuth }) {
  const [form, setForm] = useState({
      full_name: "",
      email: "",
      password: "",
      role: "student",
      city: "",
      locality: "",
    }),
    [code, setCode] = useState(""),
    [verifiedEmail, setVerifiedEmail] = useState(""),
    [otpSent, setOtpSent] = useState(false),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [otpBusy, setOtpBusy] = useState(false);
  const nav = useNavigate();
  function update(e) {
    if (
      e.target.name === "email" &&
      e.target.value.trim().toLowerCase() !== verifiedEmail
    ) {
      setVerifiedEmail("");
      setOtpSent(false);
      setCode("");
    }
    setForm({ ...form, [e.target.name]: e.target.value });
  }
  async function sendCode() {
    setError("");
    setOtpBusy(true);
    try {
      await api.post("/auth/register/send-otp", {
        email: form.email.trim(),
      });
      setOtpSent(true);
      setVerifiedEmail("");
      setCode("");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setOtpBusy(false);
    }
  }
  async function verifyCode() {
    setError("");
    setOtpBusy(true);
    try {
      await api.post("/auth/register/verify-otp", {
        email: form.email.trim(),
        code,
      });
      setVerifiedEmail(form.email.trim().toLowerCase());
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setOtpBusy(false);
    }
  }
  async function submit(e) {
    e.preventDefault();
    if (verifiedEmail !== form.email.trim().toLowerCase()) {
      setError("Verify your email before creating an account.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const { data } = await api.post("/auth/register", {
        ...form,
        locality: form.locality || null,
      });
      onAuth(data);
      nav(data.user.role === "helper" ? "/profile" : "/browse");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="auth-wrap">
      <form className="panel auth-panel wide" onSubmit={submit}>
        <span className="eyebrow">JOIN THE COMMUNITY</span>
        <h1>Create account</h1>
        <div className="form-grid">
          <label>
            Full name
            <input
              name="full_name"
              minLength="2"
              maxLength="100"
              required
              value={form.full_name}
              onChange={update}
            />
          </label>
          <label>
            Email
            <input
              type="email"
              name="email"
              required
              value={form.email}
              onChange={update}
            />
          </label>
          <label>
            Email verification
            <button
              className="btn secondary"
              type="button"
              disabled={otpBusy || !form.email}
              onClick={sendCode}
            >
              {otpBusy ? "Sending…" : otpSent ? "Resend code" : "Send code"}
            </button>
          </label>
        </div>
        {otpSent && (
          <div className="form-grid">
            <label>
              Verification code
              <input
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength="6"
                pattern="[0-9]{6}"
                required
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
              />
            </label>
            <label>
              Confirm your email
              <button
                className="btn secondary"
                type="button"
                disabled={otpBusy || code.length !== 6 || Boolean(verifiedEmail)}
                onClick={verifyCode}
              >
                {verifiedEmail ? "Email verified" : "Verify code"}
              </button>
            </label>
          </div>
        )}
        <label>
          Password
          <input
            type="password"
            name="password"
            minLength="8"
            maxLength="128"
            required
            value={form.password}
            onChange={update}
          />
          <small className="muted">At least 8 characters.</small>
        </label>
        <label>
          I want to join as
          <select name="role" value={form.role} onChange={update}>
            <option value="student">Student — post assignments</option>
            <option value="helper">Helper — find assignments</option>
          </select>
        </label>
        <div className="form-grid">
          <label>
            City
            <input
              name="city"
              minLength="2"
              required
              value={form.city}
              onChange={update}
            />
          </label>
          <label>
            Locality (optional)
            <input name="locality" value={form.locality} onChange={update} />
          </label>
        </div>
        {error && <p className="error">{error}</p>}
        <button className="btn full" disabled={busy || !verifiedEmail}>
          {busy ? "Creating…" : "Create account"}
        </button>
        <p className="center muted">
          Already registered? <Link to="/login">Login</Link>
        </p>
      </form>
    </main>
  );
}
