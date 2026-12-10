import { lazy, Suspense, useEffect, useState } from "react";
import { Navigate, Route, Routes, Link, useLocation } from "react-router-dom";
import { useAuth } from "./AuthContext";
import Login from "./pages/Login";
import Register from "./pages/Register";
import Landing from "./pages/Landing";
import Checkout from "./pages/Checkout";
import { readCart } from "./cart";

const Dashboard = lazy(() => import("./pages/Dashboard"));
const Cart = lazy(() => import("./pages/Cart"));
const OrderHistory = lazy(() => import("./pages/OrderHistory"));
const Chat = lazy(() => import("./pages/Chat"));
const TransportMarketplace = lazy(() => import("./pages/TransportMarketplace"));
const SellerDirectory = lazy(() => import("./pages/SellerDirectory"));
const BuyerDirectory = lazy(() => import("./pages/BuyerDirectory"));
const Advisor = lazy(() => import("./pages/Advisor"));

function Protected({ children }) {
  const { user, loading } = useAuth();
  if (loading) return <p>Loading...</p>;
  return user ? children : <Navigate to="/login" />;
}

function HomeRoute() {
  const { user, loading } = useAuth();
  if (loading) return <p className="loading-screen">Loading ShambaRoute...</p>;
  return user ? <Dashboard /> : <Landing />;
}

export default function App() {
  const { user, logout } = useAuth();
  const location = useLocation();
  const [cartCount, setCartCount] = useState(() => readCart().length);
  useEffect(() => {
    const updateCartCount = () => setCartCount(readCart().length);
    window.addEventListener("shamba-cart-change", updateCartCount);
    window.addEventListener("storage", updateCartCount);
    return () => {
      window.removeEventListener("shamba-cart-change", updateCartCount);
      window.removeEventListener("storage", updateCartCount);
    };
  }, []);
  return (
    <div className="app-shell">
      <header className="topbar">
        <Link to="/" className="brand">
          <span className="brand-mark" aria-hidden="true">S</span>
          <span className="brand-wordmark">ShambaRoute<small>KENYA'S FARM-TO-MARKET NETWORK</small></span>
        </Link>
        {user ? <div className="topbar-right">
          <nav className="topbar-nav" aria-label="Main navigation">
            <Link to="/">Marketplace</Link>
            <details className="nav-dropdown">
              <summary>Browse</summary>
              <div className="nav-dropdown-menu">
                <Link to="/">Products</Link>
                {user.role === "buyer" && <Link to="/cart">Cart{cartCount ? ` (${cartCount})` : ""}</Link>}
                {user.role === "buyer" && <Link to="/history">Order & payment history</Link>}
                <Link to="/sellers">Sellers</Link>
                {["farmer", "manufacturer"].includes(user.role) && <Link to="/buyers">Find buyers</Link>}
                <Link to="/transport">Transport services</Link>
              </div>
            </details>
            <Link to="/chat">Messages</Link>
            <Link to="/advisor">Advisor</Link>
          </nav>
          <div className="topbar-account">
            <span className="account-avatar" aria-hidden="true">
              {(user.business_name || user.first_name || user.username).slice(0, 1).toUpperCase()}
            </span>
            <span className="account-copy">
              <strong>{user.business_name || [user.first_name, user.last_name].filter(Boolean).join(" ") || user.username}</strong>
              <small>{user.role}</small>
            </span>
            <button className="logout-button" onClick={logout}>Log out</button>
          </div>
        </div> : <div className="public-header-right">
          <nav className="public-nav" aria-label="Main navigation">
            <Link to="/#how-it-works">How it works</Link>
            <Link to="/#roles">Who it's for</Link>
          </nav>
          <nav className="topbar-public" aria-label="Account navigation">
            <Link to="/login">Sign in</Link>
            <Link className="topbar-cta" to="/register">Join ShambaRoute</Link>
          </nav>
        </div>}
      </header>
      <main className={!user && location.pathname === "/" ? "landing-main" : undefined}>
        <Suspense fallback={<p className="loading-screen">Loading ShambaRoute...</p>}>
          <Routes>
            <Route path="/login" element={<Login />} />
            <Route path="/register" element={<Register />} />
            <Route path="/cart" element={<Protected><Cart /></Protected>} />
            <Route path="/checkout" element={<Protected><Checkout /></Protected>} />
            <Route path="/history" element={<Protected><OrderHistory /></Protected>} />
            <Route path="/" element={<HomeRoute />} />
            <Route path="/sellers" element={<Protected><SellerDirectory /></Protected>} />
            <Route path="/buyers" element={<Protected><BuyerDirectory /></Protected>} />
            <Route path="/transport" element={<Protected><TransportMarketplace /></Protected>} />
            <Route path="/chat" element={<Protected><Chat /></Protected>} />
            <Route path="/chat/:threadId" element={<Protected><Chat /></Protected>} />
            <Route path="/advisor" element={<Protected><Advisor /></Protected>} />
          </Routes>
        </Suspense>
      </main>
    </div>
  );
}
