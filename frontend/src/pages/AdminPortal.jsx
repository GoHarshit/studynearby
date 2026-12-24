import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { errorMessage } from "../api";
import { money } from "../components/AdCard";
import {
  anonymizeAdminUser,
  getAdminAds,
  getAdminTickets,
  getAdminUsers,
  updateAdminTicket,
  updateAdminUser,
  updateAdminUserStatus,
} from "../services/admin";
import { createSupportMessage } from "../services/support";

const tabs = ["Support cases", "People", "Advertisements"];

function displayDate(value) {
  return value ? new Date(value).toLocaleString() : "";
}

function displayCategory(category) {
  return category === "feature_request"
    ? "Site change suggestion"
    : category.replaceAll("_", " ");
}

function Pagination({ page, total, onChange }) {
  const pages = Math.max(1, Math.ceil(total / 50));
  if (pages < 2) return null;
  return (
    <div className="admin-pagination">
      <button
        className="btn secondary small"
        disabled={page <= 1}
        onClick={() => onChange(page - 1)}
      >
        Previous
      </button>
      <span className="muted">
        Page {page} of {pages} · {total} records
      </span>
      <button
        className="btn secondary small"
        disabled={page >= pages}
        onClick={() => onChange(page + 1)}
      >
        Next
      </button>
    </div>
  );
}

export default function AdminPortal() {
  const [searchParams] = useSearchParams();
  const [tab, setTab] = useState(tabs[0]);
  const [tickets, setTickets] = useState([]);
  const [selectedTicket, setSelectedTicket] = useState(null);
  const [users, setUsers] = useState([]);
  const [ads, setAds] = useState([]);
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [editingUser, setEditingUser] = useState(null);
  const [reply, setReply] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  async function loadTickets(selectedId = selectedTicket?.id) {
    const data = await getAdminTickets({
      status: statusFilter || undefined,
      search: search.trim() || undefined,
      page,
    });
    setTickets(data.items);
    setTotal(data.total);
    const selected =
      data.items.find((ticket) => ticket.id === selectedId) ||
      data.items.find((ticket) => ticket.id === searchParams.get("ticket")) ||
      data.items[0] ||
      null;
    setSelectedTicket(selected);
  }

  async function loadUsers() {
    const data = await getAdminUsers({
      search: search.trim() || undefined,
      page,
    });
    setUsers(data.items);
    setTotal(data.total);
  }

  async function loadAds() {
    const data = await getAdminAds({
      search: search.trim() || undefined,
      page,
    });
    setAds(data.items);
    setTotal(data.total);
  }

  async function refresh() {
    setError("");
    try {
      if (tab === "Support cases") await loadTickets();
      if (tab === "People") await loadUsers();
      if (tab === "Advertisements") await loadAds();
    } catch (requestError) {
      setError(errorMessage(requestError));
    }
  }

  useEffect(() => {
    refresh();
  }, [tab, page]);

  function runSearch() {
    if (page !== 1) {
      setPage(1);
      return;
    }
    refresh();
  }

  async function changeTicketStatus(status) {
    if (!selectedTicket) return;
    setBusy(true);
    setError("");
    try {
      const updated = await updateAdminTicket(selectedTicket.id, { status });
      setSelectedTicket(updated);
      await loadTickets(updated.id);
      setNotice("Support case status updated.");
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
    try {
      await createSupportMessage(selectedTicket.id, reply.trim());
      setReply("");
      await loadTickets(selectedTicket.id);
      setNotice("Reply sent in this support case.");
    } catch (requestError) {
      setError(errorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  async function saveUser(event) {
    event.preventDefault();
    if (!editingUser) return;
    setBusy(true);
    setError("");
    try {
      await updateAdminUser(editingUser.id, {
        full_name: editingUser.full_name,
        email: editingUser.email,
        city: editingUser.city,
        locality: editingUser.locality || null,
        bio: editingUser.bio || null,
        skills: editingUser.skills || null,
        ...(editingUser.role === "helper"
          ? {
              hourly_rate:
                editingUser.hourly_rate === ""
                  ? null
                  : Number(editingUser.hourly_rate),
            }
          : {}),
      });
      setEditingUser(null);
      await loadUsers();
      setNotice("Account details updated.");
    } catch (requestError) {
      setError(errorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  async function toggleUserStatus(user) {
    setBusy(true);
    setError("");
    try {
      await updateAdminUserStatus(user.id, !user.is_active);
      await loadUsers();
      setNotice(user.is_active ? "Account suspended." : "Account reactivated.");
    } catch (requestError) {
      setError(errorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  async function removeUser(user) {
    const confirmed = window.confirm(
      `Anonymize and deactivate ${user.full_name}? Login and new activity will be disabled; order and payment history will be retained.`,
    );
    if (!confirmed) return;
    setBusy(true);
    setError("");
    try {
      await anonymizeAdminUser(user.id);
      await loadUsers();
      setNotice("Account anonymized and deactivated.");
    } catch (requestError) {
      setError(errorMessage(requestError));
    } finally {
      setBusy(false);
    }
  }

  function updateEditingUser(event) {
    setEditingUser({
      ...editingUser,
      [event.target.name]: event.target.value,
    });
  }

  const selectedMessages = selectedTicket
    ? selectedTicket.messages?.length
      ? selectedTicket.messages
      : [
          {
            sender_role: selectedTicket.requester?.role,
            sender_name: selectedTicket.requester?.name || "Requester",
            body: selectedTicket.description,
            created_at: selectedTicket.created_at,
          },
        ]
    : [];

  return (
    <main className="container page admin-portal">
      <span className="eyebrow">STUDYNEARBY OPERATIONS</span>
      <h1>Admin portal</h1>
      <p className="muted">
        Review support cases, manage accounts, and inspect advertisements. Each
        support case has its own private conversation.
      </p>

      <div className="tabs admin-tabs" role="tablist">
        {tabs.map((item) => (
          <button
            key={item}
            className={tab === item ? "active" : ""}
            onClick={() => {
              setTab(item);
              setPage(1);
            }}
            role="tab"
            aria-selected={tab === item}
          >
            {item}
          </button>
        ))}
      </div>

      {error && <p className="error">{error}</p>}
      {notice && <p className="success">{notice}</p>}

      {tab === "Support cases" && (
        <section className="admin-section">
          <div className="admin-toolbar">
            <input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search subject, description, or user ID"
              aria-label="Search support cases"
            />
            <select
              value={statusFilter}
              onChange={(event) => setStatusFilter(event.target.value)}
              aria-label="Filter support cases by status"
            >
              <option value="">All statuses</option>
              <option value="open">Open</option>
              <option value="in_progress">In progress</option>
              <option value="resolved">Resolved</option>
            </select>
            <button className="btn small" onClick={runSearch}>
              Search
            </button>
          </div>
          <div className="admin-two-column">
            <div className="admin-list">
              {tickets.length === 0 ? (
                <p className="empty">No support cases found.</p>
              ) : (
                tickets.map((ticket) => (
                  <button
                    className={`admin-list-item${selectedTicket?.id === ticket.id ? " selected" : ""}`}
                    key={ticket.id}
                    onClick={() => setSelectedTicket(ticket)}
                  >
                    <span className="card-top">
                      <span className={`pill status-${ticket.status}`}>
                        {ticket.status.replace("_", " ")}
                      </span>
                      <small>{displayDate(ticket.updated_at)}</small>
                    </span>
                    <strong>{ticket.subject}</strong>
                    <span className="muted">
                      {ticket.requester?.name} ·{" "}
                      {displayCategory(ticket.category)}
                    </span>
                  </button>
                ))
              )}
            </div>

            {selectedTicket ? (
              <article className="card admin-case">
                <div className="card-top">
                  <span className="pill">
                    {displayCategory(selectedTicket.category)}
                  </span>
                  <small>Case {selectedTicket.id}</small>
                </div>
                <h2>{selectedTicket.subject}</h2>
                <p className="muted">
                  {selectedTicket.requester?.name} ·{" "}
                  {selectedTicket.requester?.email || "email unavailable"} ·{" "}
                  {selectedTicket.requester?.role}
                </p>
                {selectedTicket.deal_id && (
                  <p className="muted">
                    Related deal: {selectedTicket.deal_id}
                  </p>
                )}
                <label className="admin-status-control">
                  Case status
                  <select
                    value={selectedTicket.status}
                    disabled={busy}
                    onChange={(event) => changeTicketStatus(event.target.value)}
                  >
                    <option value="open">Open</option>
                    <option value="in_progress">In progress</option>
                    <option value="resolved">Resolved</option>
                  </select>
                </label>

                <div className="support-thread" aria-live="polite">
                  {selectedMessages.map((message, index) => (
                    <div
                      className={`support-message${message.sender_role === "support" ? " from-support" : ""}`}
                      key={`${message.created_at}-${index}`}
                    >
                      <div className="card-top">
                        <strong>{message.sender_name}</strong>
                        <small>{displayDate(message.created_at)}</small>
                      </div>
                      <p>{message.body}</p>
                    </div>
                  ))}
                </div>
                {selectedTicket.status !== "resolved" ? (
                  <form className="admin-reply form" onSubmit={sendReply}>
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
                ) : (
                  <p className="muted">
                    This case is resolved. Reopen it to continue the
                    conversation.
                  </p>
                )}
                {selectedTicket.notification_status === "not_configured" && (
                  <p className="muted">
                    Email is not configured; replies are saved in the portal.
                  </p>
                )}
                {selectedTicket.notification_status === "failed" && (
                  <p className="error">
                    Email delivery failed; the case message is still saved.
                  </p>
                )}
              </article>
            ) : (
              <div className="empty">Select a support case to review it.</div>
            )}
          </div>
          <Pagination page={page} total={total} onChange={setPage} />
        </section>
      )}

      {tab === "People" && (
        <section className="admin-section">
          <div className="admin-toolbar">
            <input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search name, email, or city"
              aria-label="Search accounts"
            />
            <button className="btn small" onClick={runSearch}>
              Search
            </button>
          </div>
          <div className="admin-record-list">
            {users.map((user) => (
              <article className="card admin-record" key={user.id}>
                <div className="card-top">
                  <span className="pill">{user.role}</span>
                  <span
                    className={`pill ${user.is_active ? "active" : "paused"}`}
                  >
                    {user.is_anonymized
                      ? "Anonymized"
                      : user.is_active
                        ? "Active"
                        : "Suspended"}
                  </span>
                </div>
                <h2>{user.full_name}</h2>
                <p className="muted">
                  {user.email || "Email removed"} · {user.city}
                  {user.locality ? `, ${user.locality}` : ""}
                </p>
                {user.bio && <p>{user.bio}</p>}
                {user.is_anonymized ? (
                  <p className="muted">
                    Personal details have been anonymized.
                  </p>
                ) : editingUser?.id === user.id ? (
                  <form className="admin-user-form form" onSubmit={saveUser}>
                    <label>
                      Full name
                      <input
                        name="full_name"
                        value={editingUser.full_name}
                        onChange={updateEditingUser}
                        required
                      />
                    </label>
                    <label>
                      Email
                      <input
                        name="email"
                        type="email"
                        value={editingUser.email}
                        onChange={updateEditingUser}
                        required
                      />
                    </label>
                    <label>
                      City
                      <input
                        name="city"
                        value={editingUser.city}
                        onChange={updateEditingUser}
                        required
                      />
                    </label>
                    <label>
                      Locality
                      <input
                        name="locality"
                        value={editingUser.locality || ""}
                        onChange={updateEditingUser}
                      />
                    </label>
                    <label>
                      Bio
                      <textarea
                        name="bio"
                        value={editingUser.bio || ""}
                        onChange={updateEditingUser}
                        maxLength="1000"
                      />
                    </label>
                    {user.role === "helper" && (
                      <>
                        <label>
                          Skills
                          <textarea
                            name="skills"
                            value={editingUser.skills || ""}
                            onChange={updateEditingUser}
                            maxLength="500"
                          />
                        </label>
                        <label>
                          Hourly rate (₹)
                          <input
                            name="hourly_rate"
                            type="number"
                            min="0"
                            max="100000"
                            value={editingUser.hourly_rate ?? ""}
                            onChange={updateEditingUser}
                          />
                        </label>
                      </>
                    )}
                    <div className="admin-actions">
                      <button className="btn" disabled={busy}>
                        Save changes
                      </button>
                      <button
                        className="btn secondary"
                        type="button"
                        onClick={() => setEditingUser(null)}
                      >
                        Cancel
                      </button>
                    </div>
                  </form>
                ) : (
                  <div className="admin-actions">
                    <button
                      className="btn secondary"
                      onClick={() => setEditingUser({ ...user })}
                    >
                      Edit profile
                    </button>
                    <button
                      className="btn secondary"
                      disabled={busy}
                      onClick={() => toggleUserStatus(user)}
                    >
                      {user.is_active ? "Suspend" : "Reactivate"}
                    </button>
                    <button
                      className="btn danger"
                      disabled={busy}
                      onClick={() => removeUser(user)}
                    >
                      Anonymize & deactivate
                    </button>
                  </div>
                )}
              </article>
            ))}
            {!users.length && <p className="empty">No accounts found.</p>}
          </div>
          <Pagination page={page} total={total} onChange={setPage} />
        </section>
      )}

      {tab === "Advertisements" && (
        <section className="admin-section">
          <div className="admin-toolbar">
            <input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search title, description, city"
              aria-label="Search advertisements"
            />
            <button className="btn small" onClick={runSearch}>
              Search
            </button>
          </div>
          <div className="admin-record-list">
            {ads.map((ad) => (
              <article className="card admin-record" key={ad.id}>
                <div className="card-top">
                  <span className="pill">{ad.status}</span>
                  <small>{displayDate(ad.created_at)}</small>
                </div>
                <h2>{ad.title}</h2>
                <p>{ad.description}</p>
                <p className="muted">
                  {ad.category} · {ad.city}
                  {ad.locality ? `, ${ad.locality}` : ""}
                </p>
                <p className="muted">
                  Posted by {ad.owner.name}
                  {ad.owner.email ? ` · ${ad.owner.email}` : ""}
                </p>
                <p>
                  Budget:{" "}
                  {ad.budget_min_paise != null
                    ? money(ad.budget_min_paise)
                    : "—"}
                  {" – "}
                  {ad.budget_max_paise != null
                    ? money(ad.budget_max_paise)
                    : "—"}
                </p>
              </article>
            ))}
            {!ads.length && <p className="empty">No advertisements found.</p>}
          </div>
          <Pagination page={page} total={total} onChange={setPage} />
        </section>
      )}
    </main>
  );
}
