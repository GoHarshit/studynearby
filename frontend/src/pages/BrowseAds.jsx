import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api, { errorMessage } from "../api";
import AdCard from "../components/AdCard";
import SearchBar from "../components/SearchBar";
export default function BrowseAds({ user }) {
  const [ads, setAds] = useState([]),
    [error, setError] = useState(""),
    [loading, setLoading] = useState(true),
    [filters, setFilters] = useState({});
  async function load(next = filters) {
    setLoading(true);
    setError("");
    try {
      const { data } = await api.get("/ads", { params: { ...next, page: 1 } });
      setAds(data);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => {
    load({});
  }, []);
  return (
    <main className="container page">
      <div className="section-head">
        <div>
          <span className="eyebrow">THE MARKETPLACE</span>
          <h1>Browse assignments</h1>
          <p className="muted">
            {user.role === "helper"
              ? "Showing open assignments in your registered city."
              : "Discover open assignments from the community."}
          </p>
        </div>
        {user.role === "student" && (
          <Link className="btn" to="/post-ad">
            + Post assignment
          </Link>
        )}
      </div>
      <SearchBar
        onSearch={(f) => {
          setFilters(f);
          load(f);
        }}
      />
      {error && <p className="error">{error}</p>}
      {loading ? (
        <p>Loading assignments…</p>
      ) : ads.length ? (
        <div className="grid">
          {ads.map((ad) => (
            <AdCard key={ad.id} ad={ad} />
          ))}
        </div>
      ) : (
        <div className="empty">
          <h3>No assignments found</h3>
          <p>Try a different search or category.</p>
        </div>
      )}
    </main>
  );
}
