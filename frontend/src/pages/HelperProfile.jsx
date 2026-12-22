import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import api, { errorMessage } from "../api";

export default function HelperProfile() {
  const { helperId } = useParams();
  const [profile, setProfile] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setProfile(null);
    setError("");
    api
      .get(`/profiles/helpers/${helperId}`)
      .then(({ data }) => {
        if (active) setProfile(data);
      })
      .catch((requestError) => {
        if (active) setError(errorMessage(requestError));
      });
    return () => {
      active = false;
    };
  }, [helperId]);

  if (error) {
    return (
      <main className="container page narrow">
        <p className="error">{error}</p>
        <Link className="btn secondary" to="/browse">
          Back to browse
        </Link>
      </main>
    );
  }
  if (!profile) {
    return <main className="container page narrow">Loading helper profile…</main>;
  }

  return (
    <main className="container page narrow">
      <span className="eyebrow">HELPER PROFILE</span>
      <h1>{profile.full_name}</h1>
      <section className="panel">
        <p>
          {profile.city}
          {profile.locality ? ` · ${profile.locality}` : ""}
        </p>
        {profile.rating_count ? (
          <p>
            <strong>{profile.rating_average} / 5</strong> average from{" "}
            {profile.rating_count} completed{" "}
            {profile.rating_count === 1 ? "project" : "projects"}.
          </p>
        ) : (
          <p className="muted">No project ratings yet.</p>
        )}
        {profile.hourly_rate != null && (
          <p>Hourly rate: ₹{profile.hourly_rate}</p>
        )}
        {profile.skills && <p>Skills: {profile.skills}</p>}
        {profile.bio && <p>{profile.bio}</p>}
      </section>
      <section className="panel">
        <h2>Student reviews</h2>
        {profile.reviews.length ? (
          <div className="grid">
            {profile.reviews.map((review, index) => (
              <article className="card" key={`${review.created_at}-${index}`}>
                <strong>{review.score} / 5</strong>
                {review.delay_days != null && (
                  <p className="muted">
                    {review.delay_days > 0
                      ? `Delivered ${review.delay_days} ${
                          review.delay_days === 1 ? "day" : "days"
                        } after the agreed deadline`
                      : "Delivered by the agreed deadline"}
                  </p>
                )}
                {review.comment && <p>{review.comment}</p>}
                <small className="muted">
                  {new Date(review.created_at).toLocaleDateString()}
                </small>
              </article>
            ))}
          </div>
        ) : (
          <p className="muted">Reviews will appear after completed projects.</p>
        )}
      </section>
    </main>
  );
}
