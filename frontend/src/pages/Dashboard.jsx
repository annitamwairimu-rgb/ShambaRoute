import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { MapContainer, Marker, Polyline, TileLayer } from "react-leaflet";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import api from "../api";
import { useAuth } from "../AuthContext";
import { readCart, writeCart } from "../cart";
import { fallbackProductImage } from "../productImages";

const serviceNames = {
  cold_chain: "Refrigerated cold chain",
  insulated: "Insulated transport",
  ventilated: "Ventilated transport",
  dry_storage: "Dry storage",
  crates: "Produce crates",
  careful_handling: "Careful produce handling",
  secure_packaging: "Secure / water-resistant packaging",
};
const vehicleKinds = ["boda", "pickup", "canter", "lorry"];
const serviceOptions = Object.keys(serviceNames);
const productCategories = {
  fresh_produce: "Fresh produce",
  processed_food: "Processed food",
  textiles: "Textiles & fabrics",
  footwear: "Footwear",
  home_goods: "Home & cooking",
  furniture: "Furniture & woodwork",
  fuel: "Biofuel & briquettes",
  crafts: "Crafts & handmade goods",
  other: "Other Kenyan products",
};
const productUnits = ["kg", "piece", "pair", "meter", "yard", "set", "pack", "roll", "sack", "crate", "box", "jar"];
const integerUnits = ["piece", "pair", "set", "pack", "sack", "crate", "box", "jar"];

function mpesaPayableTotal(quantity, unitPrice) {
  const quantityHundredths = Math.round(Number(quantity) * 100);
  const unitPriceCents = Math.round(Number(unitPrice) * 100);
  return Math.floor((quantityHundredths * unitPriceCents) / 10000 + 0.5);
}

function listingDefaults(role) {
  const manufacturer = role === "manufacturer";
  return {
    name: "",
    category: manufacturer ? "textiles" : "fresh_produce",
    description: "",
    brand_name: "",
    unit: manufacturer ? "meter" : "kg",
    quantity: "",
    unit_price: "",
    weight_per_unit_kg: "1",
    shelf_life_days: 3,
    photo_url: "",
  };
}

export default function Dashboard() {
  const { user } = useAuth();
  if (["farmer", "manufacturer"].includes(user.role)) return <FarmerDashboard />;
  if (user.role === "buyer") return <BuyerDashboard />;
  if (user.role === "transporter") return <TransporterDashboard />;
  return <section className="card"><h2>Admin</h2><p>Manage accounts and supplier verification in the Django admin.</p></section>;
}

function FarmerDashboard() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [listings, setListings] = useState([]);
  const [orders, setOrders] = useState([]);
  const [samples, setSamples] = useState([]);
  const [threads, setThreads] = useState([]);
  const [jobs, setJobs] = useState([]);
  const [reviews, setReviews] = useState([]);
  const [form, setForm] = useState(() => listingDefaults(user.role));
  const [error, setError] = useState("");

  const load = () => {
    api.get("/produce/", { params: { mine: 1 } }).then((r) => setListings(r.data));
    api.get("/orders/").then((r) => setOrders(r.data));
    api.get("/sample-requests/").then((r) => setSamples(r.data));
    api.get("/chat-threads/").then((r) => setThreads(r.data));
    api.get("/jobs/").then((r) => setJobs(r.data));
    api.get("/reviews/", { params: { mine: 1 } }).then((r) => setReviews(r.data));
  };
  useEffect(load, []);

  const add = async (event) => {
    event.preventDefault();
    try {
      await api.post("/produce/", { ...form, latitude: user.latitude, longitude: user.longitude, landmark: user.landmark });
      setForm(listingDefaults(user.role));
      setError("");
      load();
    } catch (e) { setError(JSON.stringify(e.response?.data || "Could not save the listing.")); }
  };

  const confirm = async (id) => {
    try { await api.post(`/orders/${id}/confirm/`); load(); }
    catch (e) { setError(e.response?.data?.detail || "Could not confirm order."); }
  };
  const respondSample = async (sample, action) => {
    try { await api.post(`/sample-requests/${sample.id}/${action}/`); load(); }
    catch (e) { setError(e.response?.data?.detail || "Could not update sample request."); }
  };
  return <div className="dashboard-stack">
    <div className="dashboard-heading"><div><p className="eyebrow">SUPPLIER WORKSPACE</p><h1>Good business starts with trust.</h1><p>Your supplier status: {user.is_verified ? <Verified /> : "Not verified yet"}</p></div></div>
    <div className="grid">
      <section className="card"><h2>Create a product listing</h2><form onSubmit={add}>
        <input placeholder="Product name (e.g. vitenge, leather shoes, jiko)" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required />
        <select aria-label="Product category" value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })}>{Object.entries(productCategories).map(([key, title]) => <option key={key} value={key}>{title}</option>)}</select>
        <textarea placeholder="Description, materials, sizes, colors, or care details" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
        <input placeholder="Brand / workshop name (optional)" value={form.brand_name} onChange={(e) => setForm({ ...form, brand_name: e.target.value })} />
        <label>Sold by unit<select value={form.unit} onChange={(e) => setForm({ ...form, unit: e.target.value })}>{productUnits.map((unit) => <option key={unit} value={unit}>{unit}</option>)}</select></label>
        <label>Available quantity ({form.unit})<input type="number" min={integerUnits.includes(form.unit) ? "1" : "0.1"} step={integerUnits.includes(form.unit) ? "1" : "0.1"} value={form.quantity} onChange={(e) => setForm({ ...form, quantity: e.target.value })} required /></label>
        <label>Price per {form.unit} (KES)<input type="number" min="0.01" step="0.01" value={form.unit_price} onChange={(e) => setForm({ ...form, unit_price: e.target.value })} required /></label>
        {form.unit !== "kg" && <label>Approx. shipping weight per {form.unit} (kg)<input type="number" min="0.001" step="0.001" value={form.weight_per_unit_kg} onChange={(e) => setForm({ ...form, weight_per_unit_kg: e.target.value })} required /></label>}
        {["fresh_produce", "processed_food"].includes(form.category) && <label>Shelf life (days)<input type="number" min="1" value={form.shelf_life_days} onChange={(e) => setForm({ ...form, shelf_life_days: e.target.value })} /></label>}
        <input type="url" placeholder="Product photo URL (optional)" value={form.photo_url} onChange={(e) => setForm({ ...form, photo_url: e.target.value })} />
        <button>Add listing</button>
      </form>{error && <p className="error">{error}</p>}</section>
      <section className="card"><h2>My listings</h2>{listings.map((p) => <div className="seller-listing" key={p.id}><p className="simple-row"><strong>{p.name}</strong><span>{p.quantity} {p.unit} · KES {p.unit_price}/{p.unit}</span></p><ProductImageUploader produce={p} onUploaded={load} /></div>)}</section>
      <section className="card wide"><h2>Sample requests <span className="count">{samples.filter((s) => s.status === "requested").length}</span></h2>
        {samples.length === 0 && <p className="muted">No sample requests yet.</p>}
        {samples.map((sample) => <div className="request-row" key={sample.id}>
          <div><strong>{sample.produce_name}</strong> · {sample.quantity} {sample.unit} sample from {sample.buyer_name}<p className="muted">{sample.delivery_address || "Buyer location on file"} · {sample.status.replace("_", " ")}</p></div>
          {sample.status === "requested" && <div className="button-row"><button onClick={() => respondSample(sample, "accept")}>Accept & arrange delivery</button><button className="button-secondary" onClick={() => respondSample(sample, "decline")}>Decline</button><button className="button-secondary" onClick={() => navigate(`/chat?produce=${sample.produce}&counterpart_id=${sample.buyer_id}`)}>Message buyer</button></div>}
        </div>)}
      </section>
      <section className="card wide"><div className="section-heading"><h2>Buyer & carrier conversations</h2><Link to="/chat">Open full inbox</Link></div>{threads.length === 0 && <p className="muted">Product and transport conversations appear here.</p>}
        {threads.slice(0, 5).map((thread) => <button className="thread-item seller-thread" key={thread.id} onClick={() => navigate(`/chat/${thread.id}`)}><span className="avatar">{thread.counterpart_name.slice(0, 1).toUpperCase()}</span><span className="thread-preview"><strong>{thread.counterpart_name}</strong><small>{thread.produce_name || thread.vehicle_label}</small><small className="muted">{thread.last_message}</small></span></button>)}
      </section>
      <section className="card wide"><h2>Incoming orders</h2>{orders.length === 0 && <p className="muted">New orders for your products will appear here.</p>}{orders.map((o) => <p className="simple-row" key={o.id}><span>{o.produce_name} · {o.quantity} {o.unit} · Products KES {o.total_price} + delivery KES {o.delivery_fee}<br /><small>From {o.buyer_name} · {o.status} · payment {o.payment_status}</small></span><span className="button-row">{o.status === "pending" && <button disabled={o.payment_status !== "paid"} onClick={() => confirm(o.id)}>{o.payment_status === "paid" ? "Confirm & arrange delivery" : "Waiting for payment"}</button>}<button className="button-secondary" onClick={() => navigate(`/chat?produce=${o.produce}&counterpart_id=${o.buyer_id}`)}>Message buyer</button></span></p>)}</section>
      <section className="card wide"><h2>Completed deliveries & reviews</h2>{jobs.filter((job) => job.status === "delivered").map((job) => <div className="review-row" key={job.id}><strong>{job.produce_name} · {job.transporter_name}</strong><ReviewForm target={{ job: job.id }} reviews={reviews} onDone={load} /></div>)}{jobs.every((job) => job.status !== "delivered") && <p className="muted">Reviews are available once a delivery is completed.</p>}</section>
    </div>
  </div>;
}

function BuyerDashboard() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [produce, setProduce] = useState([]);
  const [samples, setSamples] = useState([]);
  const [jobs, setJobs] = useState([]);
  const [qty, setQty] = useState({});
  const [sampleQty, setSampleQty] = useState({});
  const [search, setSearch] = useState("");
  const [county, setCounty] = useState("");
  const [verifiedOnly, setVerifiedOnly] = useState(false);
  const [chosenVehicle] = useState(() => {
    try { return JSON.parse(localStorage.getItem("agriPreferredVehicles") || "{}"); }
    catch { return {}; }
  });
  const [reviews, setReviews] = useState([]);
  const [notice, setNotice] = useState(location.state?.checkoutNotice || "");
  const [error, setError] = useState(location.state?.checkoutError || "");
  const [directoryVisible, setDirectoryVisible] = useState(Boolean(user.is_directory_visible));
  const [directorySaving, setDirectorySaving] = useState(false);
  const [directoryError, setDirectoryError] = useState("");

  const updateDirectoryVisibility = async (visible) => {
    setDirectorySaving(true);
    try {
      await api.patch("/auth/me/", { is_directory_visible: visible });
      setDirectoryVisible(visible);
      setDirectoryError("");
    } catch (e) {
      setDirectoryError(e.response?.data?.detail || "Could not update your buyer directory setting.");
    } finally {
      setDirectorySaving(false);
    }
  };

  const load = () => {
    api.get("/produce/", { params: { name: search, county } }).then((r) => setProduce(r.data));
    api.get("/sample-requests/").then((r) => setSamples(r.data));
    api.get("/jobs/").then((r) => setJobs(r.data));
    api.get("/reviews/", { params: { mine: 1 } }).then((r) => setReviews(r.data));
  };
  useEffect(load, [search, county]);
  const visibleProduce = produce.filter((item) => !verifiedOnly || item.farmer_verified);
  const addToCart = (item) => {
    const quantity = Number(qty[item.id] || 1);
    if (!Number.isFinite(quantity) || quantity <= 0) {
      setError("Enter a quantity before adding this listing to your cart.");
      return;
    }
    if (quantity > Number(item.quantity)) {
      setError("The requested quantity exceeds the available stock.");
      return;
    }
    const cart = readCart();
    const existing = cart.find((entry) => String(entry.produce) === String(item.id));
    const nextQuantity = Number(existing?.quantity || 0) + quantity;
    if (nextQuantity > Number(item.quantity)) {
      setError("The cart quantity would exceed the available stock.");
      return;
    }
    const next = existing
      ? cart.map((entry) => String(entry.produce) === String(item.id) ? { ...entry, quantity: nextQuantity } : entry)
      : [...cart, { produce: item.id, quantity }];
    writeCart(next);
    setError("");
    setNotice(`${quantity} ${item.unit} of ${item.name} added to your cart.`);
  };
  const requestSample = async (item) => {
    try {
      await api.post("/sample-requests/", {
        produce: item.id, quantity: sampleQty[item.id] || 1,
        preferred_vehicle: chosenVehicle[item.id] || null,
        dest_latitude: user.latitude, dest_longitude: user.longitude, delivery_address: user.landmark,
      });
      setNotice(`Sample requested from ${item.farmer_name}. You can track its status below.`);
      setError("");
      load();
    } catch (e) { setError(JSON.stringify(e.response?.data || "Sample request could not be sent.")); }
  };

  return <div className="dashboard-stack">
    <section className="buyer-hero">
      <div><p className="eyebrow">KENYA · FARM-TO-MARKET LOGISTICS</p><h1>Source well.<br /><span>Move smart.</span></h1><p>Find verified farmers and makers, request samples, and match delivery to the goods you buy.</p></div>
      <div className="hero-stats"><div><strong>{produce.length}</strong><span>available listings</span></div><div><strong>{jobs.length}</strong><span>deliveries to track</span></div><button className="button-light" onClick={() => navigate("/chat?filter=carriers")}>Carrier chats</button></div>
    </section>
    <section className="card buyer-visibility">
      <div><h2>Seller discovery</h2><p className="muted">Choose whether sellers can find your business, view your buying needs, and access your contact details.</p></div>
      <label className="checkbox-label"><input type="checkbox" checked={directoryVisible} disabled={directorySaving} onChange={(event) => updateDirectoryVisibility(event.target.checked)} /> Let sellers find me</label>
      {directoryError && <p className="error">{directoryError}</p>}
    </section>
    <section className="card search-panel">
      <div className="search-fields"><input aria-label="Search products" placeholder="Search tomatoes, grain, crafts..." value={search} onChange={(e) => setSearch(e.target.value)} />
        <input aria-label="Filter by county" placeholder="County" value={county} onChange={(e) => setCounty(e.target.value)} />
        <label className="checkbox-label"><input type="checkbox" checked={verifiedOnly} onChange={(e) => setVerifiedOnly(e.target.checked)} /> Verified suppliers</label>
      </div>
      <p className="muted">Browse farm produce, textiles, footwear, home goods, and other Kenyan products from rated local sellers.</p>
    </section>
    {(notice || error) && <div className={error ? "notice error" : "notice"}>{error || notice}<button className="dismiss" onClick={() => { setError(""); setNotice(""); }}>Dismiss</button></div>}

    <section>
      <div className="section-heading"><div><p className="eyebrow">MARKETPLACE</p><h2>Explore products</h2></div><span className="muted">{visibleProduce.length} listings</span></div>
      <div className="product-grid">
        {visibleProduce.map((item) => <article className="product-card" key={item.id}>
          <ProductImage item={item} />
          <div className="product-content">
            <div className="product-top"><span className="county-tag">{productCategories[item.category] || item.category}</span><span className="stock-tag">{item.quantity} {item.unit} available</span></div>
            <h3>{item.name}</h3>
            {(item.brand_name || item.description) && <p className="muted">{item.brand_name && `${item.brand_name} · `}{item.description}</p>}
            <div className="supplier-line"><span>By {item.farmer_name}</span>{item.farmer_verified ? <Verified /> : <span className="unverified">Not verified</span>}</div>
            <div className="price-line"><strong>KES {item.unit_price}</strong><span>/ {item.unit}</span>{["fresh_produce", "processed_food"].includes(item.category) && <span className="shelf">Keeps {item.shelf_life_days} days</span>}</div>
            <div className="supplier-rating"><Rating rating={item.farmer_rating} count={item.farmer_review_count} /><span>{item.supplier_type}</span></div>
            <p className="muted">{item.landmark || item.farmer_county || "Kenya"}</p>
            <div className="product-action">
              <label>Quantity ({item.unit})<input type="number" min={integerUnits.includes(item.unit) ? "1" : "0.1"} step={integerUnits.includes(item.unit) ? "1" : "0.1"} max={item.quantity} value={qty[item.id] || "1"} onChange={(e) => setQty({ ...qty, [item.id]: e.target.value })} /></label>
              <button onClick={() => addToCart(item)}>Add to cart</button>
            </div>
            <div className="product-action sample-action">
              <label>Sample ({item.unit})<input type="number" min={integerUnits.includes(item.unit) ? "1" : "0.1"} max="2" step={integerUnits.includes(item.unit) ? "1" : "0.1"} value={sampleQty[item.id] || 1} onChange={(e) => setSampleQty({ ...sampleQty, [item.id]: e.target.value })} /></label>
              <button className="button-secondary" onClick={() => requestSample(item)}>Request sample</button>
            </div>
            <div className="card-actions">
              <button className="text-button" onClick={() => navigate(`/chat?produce=${item.id}&counterpart_id=${item.farmer_id}`)}>Message supplier</button>
            </div>
            {chosenVehicle[item.id] && <p className="selected-service">A preferred carrier is saved for this listing.</p>}
          </div>
        </article>)}
      </div>
    </section>

    <section>
      <div className="section-heading"><div><p className="eyebrow">ORDER DESK</p><h2>Sample requests</h2></div></div>
      <div className="grid">
        <section className="card wide"><h3>Samples</h3>{samples.length === 0 && <p className="muted">No sample requests yet.</p>}
          {samples.map((sample) => <p className="simple-row" key={sample.id}><span><strong>{sample.produce_name}</strong> · {sample.quantity} {sample.unit} · {sample.supplier_name} {sample.supplier_verified && <Verified />}<br /><small>{sample.status.replace("_", " ")} · delivery code {sample.delivery_code || "pending supplier acceptance"}</small></span></p>)}
        </section>
      </div>
    </section>

    <section>
      <div className="section-heading"><div><p className="eyebrow">DELIVERY CONTROL TOWER</p><h2>Track your deliveries</h2></div></div>
      {jobs.length === 0 && <div className="card"><p className="muted">Once a supplier confirms an order or sample request, its delivery progress will show here.</p></div>}
      <div className="tracking-grid">{jobs.map((job) => <article key={job.id}><TrackingCard job={job} /><ReviewActions job={job} reviews={reviews} onDone={load} /></article>)}</div>
    </section>
  </div>;
}

function ProductImage({ item }) {
  const [failed, setFailed] = useState(false);
  const [color, setColor] = useState("");
  const [imageId, setImageId] = useState(null);
  const images = item.images || [];
  const colors = [...new Set(images.map((image) => image.color_label).filter(Boolean))];
  const visibleImages = color ? images.filter((image) => image.color_label === color) : images;
  const active = visibleImages.find((image) => image.id === imageId) || visibleImages[0];
  const source = active?.photo || item.photo_url || fallbackProductImage(item.name);
  const photoName = source.split("/").pop()?.split("?")[0]?.replace(/\.[^.]+$/, "").replace(/[^a-z0-9-]/gi, "") || "";
  return <div className="product-image-wrap">
    <div className="product-image">{source && !failed ? <img className={`product-photo product-photo-${photoName}`} src={source} alt={`${item.name}${active?.angle ? ` · ${active.angle}` : ""}`} onError={() => setFailed(true)} /> : <div className="product-image-empty">Product photo coming soon</div>}
      {images.length > 1 && <span className="image-count">{visibleImages.length} photos</span>}
    </div>
    {(images.length > 1 || colors.length > 0) && <div className="image-gallery">
      {colors.length > 0 && <div className="color-variants">{colors.map((variant) => {
        const sample = images.find((image) => image.color_label === variant);
        return <button aria-label={`Show ${variant}`} title={variant} className={color === variant ? "color-swatch selected" : "color-swatch"} style={{ backgroundColor: sample.color_hex || "#ccc" }} onClick={() => { const next = color === variant ? "" : variant; setColor(next); setImageId(next ? images.find((image) => image.color_label === next)?.id : images[0]?.id); setFailed(false); }} key={variant} />;
      })}</div>}
      {visibleImages.map((image) => <button className={active?.id === image.id ? "gallery-thumb active" : "gallery-thumb"} key={image.id} title={`${image.angle}${image.color_label ? ` · ${image.color_label}` : ""}`} onClick={() => { setColor(image.color_label || ""); setImageId(image.id); setFailed(false); }}>
        <img src={image.photo} alt={`${item.name} ${image.angle}`} />
      </button>)}
    </div>}
  </div>;
}

function ProductImageUploader({ produce, onUploaded }) {
  const [angle, setAngle] = useState("front");
  const [colorLabel, setColorLabel] = useState("");
  const [colorHex, setColorHex] = useState("#a4c46a");
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");
  const angles = ["front", "back", "side", "top", "packaging", "other"];

  const upload = async (event) => {
    const files = Array.from(event.target.files || []);
    event.target.value = "";
    if (!files.length) return;
    setUploading(true);
    setError("");
    try {
      for (const [index, file] of files.entries()) {
        const data = new FormData();
        data.append("photo", file);
        data.append("angle", angle);
        data.append("color_label", colorLabel);
        data.append("color_hex", colorLabel ? colorHex : "");
        data.append("position", String((produce.images?.length || 0) + index));
        await api.post(`/produce/${produce.id}/images/`, data, { params: { mine: 1 } });
      }
      onUploaded();
    } catch (e) { setError(e.response?.data?.photo?.[0] || e.response?.data?.detail || "Image upload failed."); }
    finally { setUploading(false); }
  };

  return <div className="image-uploader">
    <div className="image-upload-controls"><select aria-label="Photo angle" value={angle} onChange={(e) => setAngle(e.target.value)}>{angles.map((value) => <option key={value} value={value}>{value} view</option>)}</select>
      <input aria-label="Color variant label" placeholder="Color / variety (optional)" value={colorLabel} onChange={(e) => setColorLabel(e.target.value)} />
      <input aria-label="Variant color" type="color" value={colorHex} onChange={(e) => setColorHex(e.target.value)} disabled={!colorLabel} />
      <label className="upload-button">{uploading ? "Uploading..." : "Add photos"}<input type="file" accept="image/jpeg,image/png,image/webp" multiple disabled={uploading} onChange={upload} /></label>
    </div>
    {produce.images?.length > 0 && <div className="seller-thumbnails">{produce.images.map((image) => <img src={image.photo} alt={`${produce.name} ${image.angle}`} title={`${image.angle}${image.color_label ? ` · ${image.color_label}` : ""}`} key={image.id} />)}</div>}
    {error && <small className="error">{error}</small>}
    <small className="muted">Upload JPG, PNG or WebP up to 8 MB each. Add multiple views and color/variety labels.</small>
  </div>;
}

function ReviewActions({ job, reviews, onDone }) {
  if (job.status !== "delivered") return null;
  const sellerTarget = job.order ? { order: job.order } : job.sample_request ? { sample_request: job.sample_request } : null;
  return <div className="review-actions">
    {sellerTarget && <ReviewForm target={sellerTarget} reviews={reviews} onDone={onDone} />}
    {job.transporter_name && <ReviewForm target={{ job: job.id }} reviews={reviews} onDone={onDone} />}
  </div>;
}

function ReviewForm({ target, reviews, onDone }) {
  const [rating, setRating] = useState("5");
  const [comment, setComment] = useState("");
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  const targetKey = target.job ? "job" : target.order ? "order" : "sample_request";
  const targetId = target[targetKey];
  const reviewed = reviews.some((review) => String(review[targetKey]) === String(targetId));
  if (!targetId) return null;
  if (reviewed || saved) return <p className="review-done">✓ Review submitted</p>;

  const submit = async (event) => {
    event.preventDefault();
    try {
      await api.post("/reviews/", { ...target, rating: Number(rating), comment });
      setSaved(true);
      setError("");
      onDone();
    } catch (e) { setError(e.response?.data?.detail || "Could not submit review."); }
  };
  return <form className="review-form" onSubmit={submit}>
    <label>Rate {target.job ? "transporter" : "supplier / manufacturer"}
      <select value={rating} onChange={(e) => setRating(e.target.value)}><option value="5">★★★★★ · Excellent</option><option value="4">★★★★ · Good</option><option value="3">★★★ · Okay</option><option value="2">★★ · Poor</option><option value="1">★ · Very poor</option></select>
    </label>
    <input placeholder="Share a short review (optional)" value={comment} onChange={(e) => setComment(e.target.value)} maxLength={1000} />
    <button>Submit review</button>
    {error && <small className="error">{error}</small>}
  </form>;
}

function Rating({ rating, count }) {
  return <span className="supplier-rating"><strong>★ {rating ? Number(rating).toFixed(1) : "New"}</strong><small>{count ? `(${count})` : "No reviews"}</small></span>;
}

function Verified() {
  return <span className="verified-badge" title="Verified supplier">✓ Verified</span>;
}

function TrackingCard({ job }) {
  const steps = ["open", "assigned", "in_transit", "delivered"];
  const active = steps.indexOf(job.status);
  const center = [(job.pickup_lat + job.drop_lat) / 2, (job.pickup_lon + job.drop_lon) / 2];
  const pin = L.divIcon({ className: "route-pin", html: "<span>●</span>", iconSize: [20, 20], iconAnchor: [10, 10] });
  return <article className="card tracking-card">
    <div className="tracking-title"><div><p className="eyebrow">#{job.id} · {job.sample_request ? "SAMPLE" : "ORDER"}</p><h3>{job.produce_name}</h3></div><span className={`status-pill status-${job.status}`}>{job.status.replace("_", " ")}</span></div>
    <div className="progress-steps">{steps.map((step, i) => <div className={i <= active ? "progress-step active" : "progress-step"} key={step}><span>{i + 1}</span><small>{step.replace("_", " ")}</small></div>)}</div>
    <div className="map-frame"><MapContainer center={center} zoom={7} scrollWheelZoom={false}>
      <TileLayer attribution='&copy; OpenStreetMap' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
      <Marker position={[job.pickup_lat, job.pickup_lon]} icon={pin} />
      <Marker position={[job.drop_lat, job.drop_lon]} icon={pin} />
      <Polyline positions={[[job.pickup_lat, job.pickup_lon], [job.drop_lat, job.drop_lon]]} pathOptions={{ color: "#2d7a4d", dashArray: "7 8" }} />
    </MapContainer></div>
    <p className="muted">Route overview only · {job.distance_km} km · live vehicle GPS is not enabled yet.</p>
    <div className="tracking-facts"><span><small>Supplier</small><strong>{job.supplier_name}</strong></span><span><small>Transporter</small><strong>{job.transporter_name || "Waiting for acceptance"}</strong></span><span><small>Service</small><strong>{job.vehicle_details ? `${job.vehicle_details.kind} · ${job.vehicle_details.plate}` : "Not assigned"}</strong></span><span><small>Delivery estimate</small><strong>KES {job.fee}</strong></span><span><small>Freshness risk</small><strong className={`risk-${job.spoilage_risk}`}>{job.spoilage_risk === "not_applicable" ? "Not applicable" : job.spoilage_risk}</strong></span>{job.settlement && <span><small>Settlement</small><strong>{job.settlement.status} · farmer KES {job.settlement.farmer_amount}, transporter KES {job.settlement.transporter_amount}</strong></span>}</div>
    <div className="event-list"><strong>Shipment updates</strong>{job.events.map((event, i) => <p key={`${event.status}-${i}`}><span className="event-dot" />{event.status.replace("_", " ")}{event.note && ` · ${event.note}`}<small>{new Date(event.created_at).toLocaleString()}</small></p>)}</div>
  </article>;
}

function TransporterDashboard() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [vehicles, setVehicles] = useState([]);
  const [vehicleId, setVehicleId] = useState("");
  const [jobs, setJobs] = useState([]);
  const [returnMatches, setReturnMatches] = useState([]);
  const [returnMatchError, setReturnMatchError] = useState("");
  const [mine, setMine] = useState([]);
  const [codes, setCodes] = useState({});
  const [services, setServices] = useState([]);
  const [form, setForm] = useState({ kind: "pickup", plate: "", capacity_kg: "", rate_per_km: "", service_notes: "" });
  const [error, setError] = useState("");

  const load = () => {
    api.get("/vehicles/").then((r) => { setVehicles(r.data); setVehicleId((v) => v || r.data[0]?.id || ""); });
    api.get("/jobs/").then((r) => setJobs(r.data));
    api.get("/jobs/", { params: { mine: 1 } }).then((r) => setMine(r.data));
  };
  useEffect(load, []);
  useEffect(() => {
    if (!vehicleId || !user.is_verified) {
      setReturnMatches([]);
      return;
    }
    api.get("/jobs/return_matches/", { params: { vehicle: vehicleId } })
      .then(({ data }) => {
        setReturnMatches(data);
        setReturnMatchError("");
      })
      .catch((e) => {
        setReturnMatches([]);
        setReturnMatchError(e.response?.data?.detail || "Could not load return-trip matches.");
      });
  }, [vehicleId, user.is_verified]);

  const addVehicle = async (event) => {
    event.preventDefault();
    try {
      const result = await api.post("/vehicles/", { ...form, services });
      setVehicles([...vehicles, result.data]);
      setVehicleId(result.data.id);
      setForm({ kind: "pickup", plate: "", capacity_kg: "", rate_per_km: "", service_notes: "" });
      setError("");
    } catch (e) { setError(JSON.stringify(e.response?.data || "Could not add vehicle.")); }
  };
  const accept = async (id) => {
    try { await api.post(`/jobs/${id}/accept/`, { vehicle_id: vehicleId }); setError(""); load(); }
    catch (e) { setError(e.response?.data?.detail || "Could not accept job."); }
  };
  const advance = async (job) => {
    const status = job.status === "assigned" ? "in_transit" : "delivered";
    try {
      await api.post(`/jobs/${job.id}/update_status/`, { status, code: codes[job.id] });
      setError("");
      load();
    } catch (e) { setError(e.response?.data?.detail || "Could not update delivery."); }
  };

  return <div className="dashboard-stack">
    <div className="dashboard-heading"><div><p className="eyebrow">TRANSPORT PARTNER</p><h1>Move fresh, move smart.</h1><p>Show buyers your vehicle capacity and produce-care services. {user.is_verified ? "Verified drivers can accept paid delivery jobs." : "Your profile must be verified before jobs are available."}</p></div></div>
    {error && <div className="notice error">{error}</div>}
    <div className="grid">
      <section className="card"><h2>Register a vehicle</h2><form onSubmit={addVehicle}>
        <select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>{vehicleKinds.map((kind) => <option key={kind} value={kind}>{kind}</option>)}</select>
        <input placeholder="Registration plate" value={form.plate} onChange={(e) => setForm({ ...form, plate: e.target.value })} required />
        <input type="number" min="1" placeholder="Capacity (kg)" value={form.capacity_kg} onChange={(e) => setForm({ ...form, capacity_kg: e.target.value })} required />
        <input type="number" min="0" step="0.01" placeholder="Rate per km (KES)" value={form.rate_per_km} onChange={(e) => setForm({ ...form, rate_per_km: e.target.value })} required />
        <fieldset className="service-checks"><legend>Storage & handling services</legend>{serviceOptions.map((option) => <label key={option}><input type="checkbox" checked={services.includes(option)} onChange={(e) => setServices(e.target.checked ? [...services, option] : services.filter((s) => s !== option))} />{serviceNames[option]}</label>)}</fieldset>
        <input placeholder="Notes (e.g. 2–8°C, crate count)" value={form.service_notes} onChange={(e) => setForm({ ...form, service_notes: e.target.value })} />
        <button>Add vehicle</button>
      </form></section>
      <section className="card"><h2>My vehicles</h2>{vehicles.map((v) => <p className="simple-row" key={v.id}><span><strong>{v.plate}</strong> · {v.kind} · {v.capacity_kg} kg<br /><small>{v.services.map((s) => serviceNames[s]).join(" · ") || "Standard transport"}</small></span></p>)}</section>
      <section className="card wide"><h2>Return-trip matches</h2><p className="muted">Paid cargo with pickup locations within 25 km of your latest completed drop-off, sized for the selected vehicle.</p>{returnMatchError && <p className="error">{returnMatchError}</p>}{returnMatches.length === 0 && !returnMatchError && <p className="muted">Return-trip suggestions appear after you complete a delivery.</p>}{returnMatches.map((job) => <p className="simple-row" key={job.id}><span><strong>{job.produce_name}</strong> · {job.weight_kg} kg · pickup {job.pickup_distance_km} km away · route {job.return_route_km} km · KES {job.fee}<br /><small>{job.spoilage_risk === "not_applicable" ? "Non-perishable goods" : `${job.spoilage_risk} freshness risk`} · paid order from {job.buyer_name}</small></span><button disabled={!vehicleId || !user.is_verified} onClick={() => accept(job.id)}>Accept return cargo</button></p>)}</section>
      <section className="card wide"><h2>Job board</h2><label>Vehicle for new jobs <select value={vehicleId} onChange={(e) => setVehicleId(e.target.value)}>{vehicles.map((v) => <option key={v.id} value={v.id}>{v.plate} · {v.kind} · {v.capacity_kg} kg</option>)}</select></label>
          {jobs.map((job) => <p className="simple-row" key={job.id}><span><strong>{job.produce_name}</strong> · {job.weight_kg} kg · {job.distance_km} km · KES {job.fee}<br /><small>{job.spoilage_risk === "not_applicable" ? "Non-perishable goods" : `${job.spoilage_risk} freshness risk`} · {job.vehicle_details ? `Buyer preference: ${job.vehicle_details.plate}` : "Open delivery"}</small></span><span className="button-row"><button className="button-secondary" onClick={() => navigate(`/chat?vehicle=${job.vehicle || vehicleId}&counterpart_id=${job.supplier_id}`)}>Chat supplier</button><button className="button-secondary" onClick={() => navigate(`/chat?vehicle=${job.vehicle || vehicleId}&counterpart_id=${job.buyer_id}`)}>Chat buyer</button><button disabled={!vehicleId} onClick={() => accept(job.id)}>Accept job</button></span></p>)}
      </section>
      <section className="card wide"><h2>My deliveries</h2>{mine.map((job) => <p className="simple-row" key={job.id}><span><strong>{job.produce_name}</strong> · {job.status} · {job.vehicle_details?.plate}</span>
        {job.status === "in_transit" && <input className="quantity" placeholder="Buyer code" value={codes[job.id] || ""} onChange={(e) => setCodes({ ...codes, [job.id]: e.target.value })} />}
        {["assigned", "in_transit"].includes(job.status) && <button onClick={() => advance(job)}>{job.status === "assigned" ? "Start trip" : "Confirm delivery"}</button>}
      </p>)}</section>
    </div>
  </div>;
}
