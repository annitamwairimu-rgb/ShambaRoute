import { useEffect, useMemo, useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import api from "../api";
import { useAuth } from "../AuthContext";

const sellerRoles = ["farmer", "manufacturer"];

export default function BuyerDirectory() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [buyers, setBuyers] = useState([]);
  const [search, setSearch] = useState("");
  const [county, setCounty] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (!sellerRoles.includes(user?.role)) return;
    api.get("/buyers/")
      .then(({ data }) => {
        setBuyers(data);
        setError("");
      })
      .catch(() => setError("Could not load buyers. Please try again."));
  }, [user?.role]);

  const visibleBuyers = useMemo(() => buyers.filter((buyer) => {
    const text = [
      buyer.full_name, buyer.business_name, buyer.entity_type, buyer.county, buyer.town,
      buyer.products_or_needs, buyer.capacity_or_volume, buyer.vehicle_or_use_case,
    ].join(" ").toLowerCase();
    return text.includes(search.trim().toLowerCase())
      && buyer.county.toLowerCase().includes(county.trim().toLowerCase());
  }), [buyers, search, county]);

  if (!sellerRoles.includes(user?.role)) return <Navigate to="/" replace />;

  return <div className="dashboard-stack">
    <section className="seller-directory-hero">
      <div>
        <p className="eyebrow">SHAMBAROUTE BUYER DIRECTORY</p>
        <h1>Find buyers for your products.</h1>
        <p>Browse buyers who have chosen to be discoverable, review what they need, and reach out directly.</p>
      </div>
      <button className="button-secondary" onClick={() => navigate("/")}>Back to supplier workspace</button>
    </section>
    <section className="card search-panel">
      <div className="search-fields">
        <input aria-label="Search buyers" placeholder="Search buyers, businesses, or product needs..." value={search} onChange={(event) => setSearch(event.target.value)} />
        <input aria-label="Filter buyers by county" placeholder="County" value={county} onChange={(event) => setCounty(event.target.value)} />
      </div>
      <p className="muted">Buyer contact details are available only to signed-in sellers. Please use them respectfully.</p>
    </section>
    {error && <div className="notice error">{error}</div>}
    <section>
      <div className="section-heading">
        <div><p className="eyebrow">BUYERS OPEN TO CONTACT</p><h2>Buyer opportunities</h2></div>
        <span className="muted">{visibleBuyers.length} buyers</span>
      </div>
      {!visibleBuyers.length && !error && <div className="card"><p className="muted">No buyers match these filters yet.</p></div>}
      <div className="seller-directory">
        {visibleBuyers.map((buyer) => <article className="card buyer-card" key={buyer.id}>
          <div className="seller-card-head">
            <div className="avatar">{buyer.full_name.slice(0, 1).toUpperCase()}</div>
            <div>
              <h3>{buyer.business_name || buyer.full_name}</h3>
              <p>{buyer.full_name}{buyer.entity_type ? ` · ${buyer.entity_type}` : ""}</p>
              <p>{[buyer.town, buyer.county].filter(Boolean).join(", ") || "Kenya"}</p>
            </div>
            {buyer.is_verified && <span className="verified-badge">✓ Verified</span>}
          </div>
          <p className="seller-rating">★ {buyer.directory_rating ? Number(buyer.directory_rating).toFixed(1) : "New"} buyer rating</p>
          {buyer.products_or_needs && <div className="buyer-needs"><strong>Looking for</strong><p>{buyer.products_or_needs}</p></div>}
          {buyer.capacity_or_volume && <p className="buyer-profile-detail"><strong>Order capacity:</strong> {buyer.capacity_or_volume}</p>}
          {buyer.vehicle_or_use_case && <p className="buyer-profile-detail"><strong>Use case:</strong> {buyer.vehicle_or_use_case}</p>}
          <div className="buyer-contact-actions">
            <button onClick={() => navigate(`/chat?counterpart_id=${buyer.id}`)}>ShambaRoute message</button>
            {buyer.phone && <a className="button-secondary" href={`sms:${buyer.phone}`}>Text</a>}
            {buyer.phone && <a className="button-secondary" href={`tel:${buyer.phone}`}>Call</a>}
            {buyer.email && <a className="button-secondary" href={`mailto:${buyer.email}`}>Email</a>}
          </div>
        </article>)}
      </div>
    </section>
  </div>;
}
