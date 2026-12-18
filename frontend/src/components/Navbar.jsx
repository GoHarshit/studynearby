import { Link, NavLink } from "react-router-dom";

export default function Navbar({ user, onLogout, unreadMessageCount = 0 }) {
  return (
    <header className="navbar">
      <Link className="brand" to="/">
        StudyNearby<span>.</span>
      </Link>
      <nav>
        {user ? (
          <>
            <NavLink to="/browse">Browse</NavLink>
            {user.role === "student" && (
              <>
                <NavLink to="/post-ad">Post an ad</NavLink>
                <NavLink to="/my-ads">My ads</NavLink>
              </>
            )}
            {(user.role === "student" || user.role === "helper") && (
              <NavLink to="/messages" className="messages-nav-link">
                Messages
                {unreadMessageCount > 0 && (
                  <span
                    className="unread-badge"
                    aria-label={`${unreadMessageCount} unread messages`}
                  >
                    {unreadMessageCount > 99 ? "99+" : unreadMessageCount}
                  </span>
                )}
              </NavLink>
            )}
            <NavLink to="/orders">Orders</NavLink>
            <NavLink to="/support">Support</NavLink>
            {user.is_support_admin && (
              <NavLink to="/admin">Admin portal</NavLink>
            )}
            <NavLink to="/profile">Profile</NavLink>
            <button className="btn small danger logout-nav" onClick={onLogout}>
              Logout
            </button>
          </>
        ) : (
          <>
            <NavLink to="/login">Login</NavLink>
            <Link className="btn small" to="/register">
              Create account
            </Link>
          </>
        )}
      </nav>
    </header>
  );
}
