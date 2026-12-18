import { Link } from "react-router-dom";
export default function Home({ user }) {
  return (
    <main>
      <section className="hero">
        <div className="hero-inner">
          <span className="eyebrow">STUDY. CREATE. COLLABORATE.</span>
          <h1>
            Turn assignment challenges into <em>opportunities.</em>
          </h1>
          <p>
            Connect students who need assignment support with nearby helpers.
            Discuss requirements, negotiate fairly and manage work in one place.
          </p>
          <div className="hero-actions">
            <Link className="btn" to={user ? "/browse" : "/register"}>
              {user ? "Explore assignments" : "Get started"}
            </Link>
            <Link className="btn secondary" to="/browse">
              Browse marketplace
            </Link>
          </div>
          <div className="hero-note">
            Built for student communities across India
          </div>
        </div>
      </section>
      <section className="container feature-grid">
        <article className="feature">
          <b>01 / Discover</b>
          <h3>Find nearby work</h3>
          <p>
            Browse open assignments in your city and filter by category or
            budget.
          </p>
        </article>
        <article className="feature">
          <b>02 / Discuss</b>
          <h3>Chat privately</h3>
          <p>Discuss the scope without exposing personal contact details.</p>
        </article>
        <article className="feature">
          <b>03 / Agree</b>
          <h3>Negotiate transparently</h3>
          <p>Send offers, counter-offers and track accepted work.</p>
        </article>
      </section>
    </main>
  );
}
