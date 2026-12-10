import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import api from "../api";
import { useAuth } from "../AuthContext";

const serviceNames = {
  cold_chain: "Cold chain", insulated: "Insulated", ventilated: "Ventilated",
  dry_storage: "Dry storage", crates: "Reusable crates", careful_handling: "Careful handling",
  secure_packaging: "Secure / water-resistant packaging",
};

export default function TransportMarketplace() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const produceId = params.get("produce") || "";
  const initialQuantity = params.get("quantity") || "";
  const [offers, setOffers] = useState([]);
  const [serviceFilters, setServiceFilters] = useState([]);
  const [county, setCounty] = useState("");
  const [product, setProduct] = useState(null);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState(() => {
    try { return JSON.parse(localStorage.getItem("agriPreferredVehicles") || "{}"); }
    catch { return {}; }
  });

  useEffect(() => {
    if (produceId) {
      api.get(`/produce/${produceId}/`).then((r) => setProduct(r.data)).catch(() => setProduct(null));
    }
  }, [produceId]);

  useEffect(() => {
    api.get("/vehicles/catalog/", { params: { produce: produceId || undefined, quantity_kg: initialQuantity || undefined, county: county || undefined } })
      .then((r) => { setOffers(r.data); setError(""); })
      .catch((e) => setError(e.response?.data?.detail || "Could not load transport offers."));
  }, [produceId, initialQuantity, county]);

  const visible = offers.filter((vehicle) => servicesFilter(vehicle, serviceFilters));
  const toggleService = (key) => setServiceFilters((current) => current.includes(key) ? current.filter((value) => value !== key) : [...current, key]);

  const startChat = async (vehicle) => {
    try {
      const { data } = await api.post("/chat-threads/", { counterpart_id: vehicle.transporter_id, vehicle_id: vehicle.id });
      navigate(`/chat/${data.id}`);
    } catch (e) { setError(e.response?.data?.detail || "Could not open carrier chat."); }
  };

  const choose = (vehicle) => {
    const next = { ...selected };
    if (produceId) next[produceId] = vehicle.id;
    localStorage.setItem("agriPreferredVehicles", JSON.stringify(next));
    setSelected(next);
    if (produceId) navigate("/");
  };

  return <div className="dashboard-stack">
    <section className="transport-hero"><p className="eyebrow">SHAMBAROUTE LOGISTICS EXCHANGE</p><h1>Find the right way<br />to move your goods.</h1><p>Compare carrier capacity, cold-chain and handling services, rates and reviews.</p>
      {product && <span className="selected-product">Matching services for {product.name}{initialQuantity ? ` · ${initialQuantity} ${product.unit}` : ""} · about {product.weight_per_unit_kg} kg per {product.unit}</span>}
      <div className="transport-hero-actions"><button className="button-light" onClick={() => navigate("/")}>← {user.role === "buyer" ? "Back to buyer marketplace" : "Back to dashboard"}</button><button className="button-ghost" onClick={() => navigate("/chat?filter=carriers")}>Open carrier messages</button></div>
    </section>
    <section className="card transport-filters">
      <label>County<input placeholder="Any county" value={county} onChange={(e) => setCounty(e.target.value)} /></label>
      <fieldset className="service-checks"><legend>Filter by offered service</legend>{Object.entries(serviceNames).map(([key, title]) => <label key={key}><input type="checkbox" checked={serviceFilters.includes(key)} onChange={() => toggleService(key)} />{title}</label>)}</fieldset>
    </section>
    {error && <div className="notice error">{error}</div>}
    <div className="section-heading"><div><p className="eyebrow">CARRIER DIRECTORY</p><h2>{visible.length} transport offers</h2></div><span className="muted">Profiles are listed by carriers. Confirm availability and handling conditions in chat.</span></div>
    {!visible.length && <div className="card"><p className="muted">No transport offers match these filters. Ask a carrier to register a vehicle and its services.</p></div>}
    <div className="transport-grid">{visible.map((vehicle) => <article className="card carrier-card" key={vehicle.id}>
      <div className="carrier-icon">{vehicle.kind === "boda" ? "🏍️" : vehicle.kind === "lorry" ? "🚛" : "🚚"}</div>
      <div className="carrier-heading"><div><h3>{vehicle.transporter_name}</h3><p>{vehicle.transporter_county || "Kenya"} · {vehicle.kind} · {vehicle.plate}</p></div><Rating rating={vehicle.transporter_rating} count={vehicle.review_count} /></div>
      <div className="capacity-line"><span>Capacity</span><strong>{vehicle.capacity_kg.toLocaleString()} kg</strong><span>Rate</span><strong>KES {vehicle.rate_per_km}/km</strong></div>
      {Number.isFinite(vehicle.match_percent) && <div className="match-line"><span>Product-service match</span><strong>{vehicle.match_percent}%</strong>{vehicle.estimated_fee && <small>Est. KES {vehicle.estimated_fee} · {vehicle.distance_km} km</small>}</div>}
      <div className="service-tags">{vehicle.services.map((service) => <span key={service}>{serviceNames[service] || service}</span>)}</div>
      {vehicle.service_notes && <p className="carrier-notes">{vehicle.service_notes}</p>}
      <div className="button-row"><button onClick={() => startChat(vehicle)}>Message carrier</button>{produceId && user.role === "buyer" && <button className="button-secondary" onClick={() => choose(vehicle)}>{String(selected[produceId]) === String(vehicle.id) ? "Selected" : "Choose service"}</button>}</div>
    </article>)}</div>
  </div>;
}

function servicesFilter(vehicle, selectedServices) {
  const filters = selectedServices.filter((service) => service in serviceNames);
  return !filters.length || filters.every((service) => vehicle.services.includes(service));
}

function Rating({ rating, count }) {
  return <span className="carrier-rating">★ {rating ? Number(rating).toFixed(1) : "New"} <small>{count ? `(${count})` : ""}</small></span>;
}
