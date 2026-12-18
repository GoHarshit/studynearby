import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api, { errorMessage } from "../api";
import AdCard from "../components/AdCard";
export default function MyAds() {
  const [ads, setAds] = useState([]),
    [error, setError] = useState("");
  async function load() {
    try {
      const { data } = await api.get("/ads/my");
      setAds(data);
    } catch (e) {
      setError(errorMessage(e));
    }
  }
  useEffect(() => {
    load();
  }, []);
  async function status(id, value) {
    try {
      await api.patch(`/ads/${id}/status`, { status: value });
      await load();
    } catch (e) {
      setError(errorMessage(e));
    }
  }
  return (
    <main className="container page">
      <div className="section-head">
        <div>
          <span className="eyebrow">YOUR LISTINGS</span>
          <h1>My advertisements</h1>
        </div>
        <Link className="btn" to="/post-ad">
          + New ad
        </Link>
      </div>
      {error && <p className="error">{error}</p>}
      {ads.length ? (
        <div className="grid">
          {ads.map((ad) => (
            <div key={ad.id}>
              <AdCard ad={ad} />
              <div className="actions status-actions">
                {ad.status === "open" ? (
                  <button
                    className="btn secondary"
                    onClick={() => status(ad.id, "paused")}
                  >
                    Pause
                  </button>
                ) : ad.status === "paused" ? (
                  <button className="btn" onClick={() => status(ad.id, "open")}>
                    Reopen
                  </button>
                ) : (
                  <span className="muted">
                    Closed listings cannot be reopened.
                  </span>
                )}
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="empty">You have not posted any assignments yet.</div>
      )}
    </main>
  );
}
