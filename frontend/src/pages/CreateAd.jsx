import { useState } from "react";
import { useNavigate } from "react-router-dom";
import api, { errorMessage } from "../api";
import { uploadAttachment } from "../services/ads";
export default function CreateAd({ user }) {
  const nav = useNavigate(),
    [form, setForm] = useState({
      title: "",
      description: "",
      category: "School project",
      budget_min_rupees: "",
      budget_max_rupees: "",
      deadline: "",
      city: user.city,
      locality: user.locality || "",
    }),
    [files, setFiles] = useState([]),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  function update(e) {
    setForm({ ...form, [e.target.name]: e.target.value });
  }
  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const payload = {
        ...form,
        budget_min_rupees:
          form.budget_min_rupees === "" ? null : Number(form.budget_min_rupees),
        budget_max_rupees:
          form.budget_max_rupees === "" ? null : Number(form.budget_max_rupees),
        deadline: form.deadline
          ? new Date(`${form.deadline}T00:00:00`).toISOString()
          : null,
        locality: form.locality || null,
      };
      const ad = await api.post("/ads", payload).then((r) => r.data);
      for (const file of files) await uploadAttachment(ad.id, file);
      nav(`/ads/${ad.id}`);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="container page narrow">
      <span className="eyebrow">CREATE LISTING</span>
      <h1>Post an assignment</h1>
      <p className="muted">Your city must match the city on your account.</p>
      <form className="panel form" onSubmit={submit}>
        <label>
          Assignment title
          <input
            name="title"
            minLength="5"
            maxLength="150"
            required
            value={form.title}
            onChange={update}
            placeholder="e.g. Class 10 science model"
          />
        </label>
        <label>
          Description
          <textarea
            name="description"
            minLength="20"
            maxLength="5000"
            required
            rows="5"
            value={form.description}
            onChange={update}
          />
        </label>
        <label>
          Category
          <select name="category" value={form.category} onChange={update}>
            {[
              "School project",
              "Drawing & craft",
              "Holiday homework",
              "Maths guidance",
              "Science guidance",
              "Other learning support",
            ].map((x) => (
              <option key={x}>{x}</option>
            ))}
          </select>
        </label>
        <div className="form-grid">
          <label>
            Minimum budget (₹)
            <input
              type="number"
              min="0"
              max="100000"
              value={form.budget_min_rupees}
              name="budget_min_rupees"
              onChange={update}
            />
          </label>
          <label>
            Maximum budget (₹)
            <input
              type="number"
              min="1"
              max="100000"
              value={form.budget_max_rupees}
              name="budget_max_rupees"
              onChange={update}
            />
          </label>
        </div>
        <label>
          Deadline
          <input
            type="date"
            name="deadline"
            value={form.deadline}
            onChange={update}
          />
        </label>
        <div className="form-grid">
          <label>
            City
            <input name="city" required value={form.city} readOnly />
          </label>
          <label>
            Locality
            <input name="locality" value={form.locality} onChange={update} />
          </label>
        </div>
        <label>
          Attachments (PDF, DOCX, JPG, PNG; max 10 MB each)
          <input
            type="file"
            multiple
            accept=".pdf,.docx,.jpg,.jpeg,.png"
            onChange={(e) => setFiles(Array.from(e.target.files || []))}
          />
        </label>
        {files.map((f) => (
          <small key={f.name} className="muted">
            {f.name}
          </small>
        ))}
        {error && <p className="error">{error}</p>}
        <button className="btn" disabled={busy}>
          {busy ? "Publishing…" : "Publish assignment"}
        </button>
      </form>
    </main>
  );
}
