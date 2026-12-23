import { useEffect, useState } from "react";
import { Routes, Route, Navigate, useNavigate } from "react-router-dom";
import api from "./api";
import Navbar from "./components/Navbar";
import ProtectedRoute from "./components/ProtectedRoute";
import Home from "./pages/Home";
import Login from "./pages/Login";
import Register from "./pages/Register";
import BrowseAds from "./pages/BrowseAds";
import CreateAd from "./pages/CreateAd";
import AdDetails from "./pages/AdDetails";
import MyAds from "./pages/MyAds";
import Messages from "./pages/Messages";
import MyOrders from "./pages/MyOrders";
import Profile from "./pages/Profile";
import HelperProfile from "./pages/HelperProfile";
import Support from "./pages/Support";
import AdminPortal from "./pages/AdminPortal";

export default function App() {
  const navigate = useNavigate();
  const [user, setUser] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem("studynearby_user") || "null");
    } catch {
      return null;
    }
  });
  const [checking, setChecking] = useState(
    Boolean(localStorage.getItem("studynearby_token")),
  );
  const [unreadMessageCount, setUnreadMessageCount] = useState(0);

  useEffect(() => {
    if (!user) {
      setUnreadMessageCount(0);
      return;
    }

    let active = true;
    async function refreshUnreadCount() {
      try {
        const { data } = await api.get("/conversations/unread-count");
        if (active) setUnreadMessageCount(data.unread_count || 0);
      } catch (error) {
        if (active) {
          console.error("Failed to refresh unread message count.", error);
        }
      }
    }

    refreshUnreadCount();
    const timer = window.setInterval(refreshUnreadCount, 10000);
    window.addEventListener(
      "studynearby:unread-count-refresh",
      refreshUnreadCount,
    );
    return () => {
      active = false;
      window.clearInterval(timer);
      window.removeEventListener(
        "studynearby:unread-count-refresh",
        refreshUnreadCount,
      );
    };
  }, [user]);

  useEffect(() => {
    if (!localStorage.getItem("studynearby_token")) {
      setChecking(false);
      return;
    }
    api
      .get("/auth/me")
      .then(({ data }) => {
        setUser(data);
        localStorage.setItem("studynearby_user", JSON.stringify(data));
      })
      .catch(() => {
        localStorage.removeItem("studynearby_token");
        localStorage.removeItem("studynearby_user");
        setUser(null);
      })
      .finally(() => setChecking(false));
  }, []);

  function onAuth(data) {
    localStorage.setItem("studynearby_token", data.access_token);
    localStorage.setItem("studynearby_user", JSON.stringify(data.user));
    setUser(data.user);
  }
  function logout() {
    localStorage.removeItem("studynearby_token");
    localStorage.removeItem("studynearby_user");
    setUser(null);
    setUnreadMessageCount(0);
    navigate("/", { replace: true });
  }
  if (checking) return <div className="loading">Loading StudyNearby…</div>;

  return (
    <>
      <Navbar
        user={user}
        onLogout={logout}
        unreadMessageCount={unreadMessageCount}
      />
      <Routes>
        <Route path="/" element={<Home user={user} />} />
        <Route
          path="/login"
          element={user ? <Navigate to="/browse" /> : <Login onAuth={onAuth} />}
        />
        <Route
          path="/register"
          element={
            user ? <Navigate to="/browse" /> : <Register onAuth={onAuth} />
          }
        />
        <Route
          path="/browse"
          element={
            <ProtectedRoute user={user}>
              <BrowseAds user={user} />
            </ProtectedRoute>
          }
        />
        <Route
          path="/post-ad"
          element={
            <ProtectedRoute user={user}>
              <CreateAd user={user} />
            </ProtectedRoute>
          }
        />
        <Route
          path="/ads/:id"
          element={
            <ProtectedRoute user={user}>
              <AdDetails user={user} />
            </ProtectedRoute>
          }
        />
        <Route
          path="/my-ads"
          element={
            <ProtectedRoute user={user}>
              <MyAds user={user} />
            </ProtectedRoute>
          }
        />
        <Route
          path="/messages"
          element={
            <ProtectedRoute user={user}>
              <Messages user={user} />
            </ProtectedRoute>
          }
        />
        <Route
          path="/orders"
          element={
            <ProtectedRoute user={user}>
              <MyOrders user={user} />
            </ProtectedRoute>
          }
        />
        <Route
          path="/support"
          element={
            <ProtectedRoute user={user}>
              <Support />
            </ProtectedRoute>
          }
        />
        <Route
          path="/admin"
          element={
            <ProtectedRoute user={user}>
              <AdminPortal />
            </ProtectedRoute>
          }
        />
        <Route
          path="/profile"
          element={
            <ProtectedRoute user={user}>
              <Profile user={user} onLogout={logout} />
            </ProtectedRoute>
          }
        />
        <Route path="/helpers/:helperId" element={<HelperProfile />} />
        <Route path="*" element={<Navigate to="/" />} />
      </Routes>
      <footer className="footer">
        StudyNearby · Learn, collaborate and grow nearby.
      </footer>
    </>
  );
}
