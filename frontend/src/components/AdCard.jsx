import { Link } from "react-router-dom";
export const money = (paise) =>
  paise == null
    ? "Not specified"
    : `₹${(Number(paise) / 100).toLocaleString("en-IN")}`;
export default function AdCard({ ad }) {
  return (
    <article className="card ad-card">
      <div className="card-top">
        <span className="pill">{ad.category}</span>
        <span className="muted">
          {ad.city}
          {ad.locality ? ` · ${ad.locality}` : ""}
        </span>
      </div>
      <h3>
        <Link to={`/ads/${ad.id}`}>{ad.title}</Link>
      </h3>
      <p className="clamp">{ad.description}</p>
      <div className="ad-meta">
        <b>
          {money(ad.budget_min_paise)} – {money(ad.budget_max_paise)}
        </b>
        <span>{ad.status}</span>
      </div>
      <Link className="text-link" to={`/ads/${ad.id}`}>
        View details →
      </Link>
    </article>
  );
}
