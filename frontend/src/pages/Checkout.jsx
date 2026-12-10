import { useEffect, useMemo, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { MapContainer, Marker, TileLayer, useMapEvents } from "react-leaflet";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import api from "../api";
import { useAuth } from "../AuthContext";
import { readCart, writeCart } from "../cart";

const serviceNames = {
  cold_chain: "Cold chain",
  insulated: "Insulated",
  ventilated: "Ventilated",
  dry_storage: "Dry storage",
  crates: "Reusable crates",
  careful_handling: "Careful handling",
  secure_packaging: "Secure packaging",
};
const defaultMapCenter = [-1.286389, 36.817223];
const destinationPin = L.divIcon({ className: "destination-pin", html: "<span></span>", iconSize: [22, 22], iconAnchor: [11, 11] });

function MapDestinationPicker({ position, onChange }) {
  useMapEvents({ click: ({ latlng }) => onChange(latlng.lat, latlng.lng) });
  return <Marker position={position} icon={destinationPin} />;
}

export default function Checkout() {
  const { user } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [products, setProducts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [offersLoading, setOffersLoading] = useState(false);
  const [offers, setOffers] = useState({});
  const [selectedVehicles, setSelectedVehicles] = useState({});
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [phone, setPhone] = useState(user.phone || "");
  const [locationMode, setLocationMode] = useState("map");
  const [latitude, setLatitude] = useState(String(user.latitude ?? ""));
  const [longitude, setLongitude] = useState(String(user.longitude ?? ""));
  const [hasDestinationPin, setHasDestinationPin] = useState(user.latitude != null && user.longitude != null);
  const [county, setCounty] = useState(user.county || "");
  const [town, setTown] = useState(user.town || "");
  const [deliveryAddress, setDeliveryAddress] = useState(user.landmark || "");

  const destination = useMemo(() => ({
    latitude: Number(latitude),
    longitude: Number(longitude),
  }), [latitude, longitude]);
  const sellers = useMemo(() => {
    const groups = new Map();
    products.forEach((product) => {
      const key = String(product.farmer_id);
      if (!groups.has(key)) groups.set(key, { key, name: product.farmer_name, products: [] });
      groups.get(key).products.push(product);
    });
    return [...groups.values()];
  }, [products]);

  useEffect(() => {
    let active = true;
    const cart = location.state?.items?.length ? location.state.items : readCart();
    if (!cart.length) {
      setError("Your cart is empty. Add products before checking out.");
      setLoading(false);
      return () => { active = false; };
    }

    api.get("/produce/", { params: { ids: cart.map((entry) => entry.produce).join(",") } })
      .then(({ data }) => {
        if (!active) return;
        const productsById = new Map(data.map((product) => [String(product.id), product]));
        if (cart.some((entry) => !productsById.has(String(entry.produce)))) {
          setError("Some saved listings are no longer available. Return to your cart to remove them.");
          return;
        }
        const items = cart.map((entry) => ({
          ...productsById.get(String(entry.produce)),
          cartQuantity: entry.quantity,
        }));
        setProducts(items);
        if (!items.length) setError("Your cart is empty. Add products before checking out.");
      })
      .catch((loadError) => {
        if (active) setError(loadError.response?.data?.detail || "Could not load the products in your cart.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, [location.state]);

  useEffect(() => {
    if (!products.length || !hasDestinationPin || !Number.isFinite(destination.latitude) || !Number.isFinite(destination.longitude)) {
      setOffers({});
      return undefined;
    }
    let active = true;
    setOffersLoading(true);
    setOffers({});
    Promise.all(products.map(async (product) => {
      const { data } = await api.get("/vehicles/catalog/", {
        params: {
          produce: product.id,
          quantity_kg: product.cartQuantity,
          dest_latitude: destination.latitude,
          dest_longitude: destination.longitude,
        },
      });
      return { productId: product.id, vehicles: data };
    })).then((results) => {
      if (!active) return;
      const next = {};
      sellers.forEach((seller) => {
        const perProduct = seller.products.map((product) =>
          results.find((result) => String(result.productId) === String(product.id))?.vehicles || []
        );
        const commonIds = perProduct.length
          ? perProduct[0].map((vehicle) => vehicle.id).filter((id) =>
            perProduct.every((list) => list.some((vehicle) => String(vehicle.id) === String(id)))
          )
          : [];
        next[seller.key] = commonIds.map((id) => {
          const matches = perProduct.map((list) => list.find((vehicle) => String(vehicle.id) === String(id)));
          return {
            ...matches[0],
            estimated_fee: matches.reduce((sum, vehicle) => sum + Number(vehicle.estimated_fee || 0), 0),
            distance_km: matches.reduce((sum, vehicle) => sum + Number(vehicle.distance_km || 0), 0),
            match_percent: Math.round(matches.reduce((sum, vehicle) => sum + Number(vehicle.match_percent || 0), 0) / matches.length),
            services: [...new Set(matches.flatMap((vehicle) => vehicle.services))],
          };
        }).sort((a, b) => a.estimated_fee - b.estimated_fee);
      });
      setOffers(next);
      setError("");
    }).catch((offerError) => {
      if (active) {
        setOffers({});
        setError(offerError.response?.data?.detail || "Could not find transport services for this destination.");
      }
    }).finally(() => {
      if (active) setOffersLoading(false);
    });
    return () => { active = false; };
  }, [products, sellers, destination, hasDestinationPin]);

  if (user.role !== "buyer") return <Navigate to="/" replace />;

  const setPin = (lat, lon) => {
    setLatitude(String(lat));
    setLongitude(String(lon));
    setHasDestinationPin(true);
  };
  const productSubtotal = products.reduce(
    (sum, product) => sum + Number(product.cartQuantity) * Number(product.unit_price), 0,
  );
  const deliveryEstimate = sellers.reduce((sum, seller) => {
    const selected = (offers[seller.key] || []).find(
      (vehicle) => String(vehicle.id) === String(selectedVehicles[seller.key]),
    );
    return sum + Number(selected?.estimated_fee || 0);
  }, 0);

  const startCarrierChat = async (vehicle) => {
    try {
      const { data } = await api.post("/chat-threads/", {
        counterpart_id: vehicle.transporter_id,
        vehicle_id: vehicle.id,
      });
      navigate(`/chat/${data.id}`);
    } catch (chatError) {
      setError(chatError.response?.data?.detail || "Could not open carrier chat.");
    }
  };

  const placeOrders = async (event) => {
    event.preventDefault();
    const normalizedPhone = phone.replace(/[\s-]/g, "");
    if (!/^(?:\+?254|0)[17]\d{8}$/.test(normalizedPhone)) {
      setError("Enter a Kenyan mobile number, such as 0712345678.");
      return;
    }
    if (!hasDestinationPin || !Number.isFinite(destination.latitude) || !Number.isFinite(destination.longitude)
      || destination.latitude < -90 || destination.latitude > 90
      || destination.longitude < -180 || destination.longitude > 180) {
      setError("Choose a valid destination pin or enter valid coordinates.");
      return;
    }
    if (products.some((product) => !Number(product.cartQuantity) || Number(product.cartQuantity) <= 0
      || Number(product.cartQuantity) > Number(product.quantity))) {
      setError("Check each cart quantity against the available stock.");
      return;
    }
    if (sellers.some((seller) => (offers[seller.key] || []).length
      && !selectedVehicles[seller.key])) {
      setError("Choose a transport service for each seller with available offers.");
      return;
    }
    if (offersLoading) {
      setError("Wait for transport options to finish loading.");
      return;
    }

    const address = [deliveryAddress, town, county].filter(Boolean).join(", ").slice(0, 200);
    setSubmitting(true);
    setError("");
    try {
      const { data } = await api.post("/orders/checkout/", {
        items: products.map((product) => ({
          produce: product.id,
          quantity: product.cartQuantity,
          preferred_vehicle: selectedVehicles[String(product.farmer_id)] || null,
        })),
        dest_latitude: destination.latitude,
        dest_longitude: destination.longitude,
        delivery_address: address,
      });
      const results = [];
      for (const group of data.groups) {
        try {
          const payment = await api.post("/orders/pay-shipment/", {
            batch_id: group.batch_id,
            phone_number: normalizedPhone,
          });
          results.push(`${group.seller_name}: ${payment.data.detail}`);
        } catch (paymentError) {
          const detail = paymentError.response?.data?.detail || "M-Pesa prompt could not be started.";
          results.push(`${group.seller_name}: ${detail}`);
        }
      }
      writeCart([]);
      navigate("/", {
        replace: true,
        state: {
          checkoutNotice: `Created ${data.groups.reduce((sum, group) => sum + group.orders.length, 0)} orders. ${results.join(" ")}`,
        },
      });
    } catch (checkoutError) {
      const detail = checkoutError.response?.data?.detail || checkoutError.response?.data?.items
        || JSON.stringify(checkoutError.response?.data || "Checkout could not be completed.");
      setError(typeof detail === "string" ? detail : detail.join(" "));
      setSubmitting(false);
    }
  };

  if (loading) return <section className="checkout-page"><p className="muted">Loading your checkout…</p></section>;
  if (!products.length) return <section className="checkout-page">
    <Link className="checkout-back" to="/cart">← Back to cart</Link>
    <p className="notice error">{error || "Your cart is empty."}</p>
    <Link className="landing-button landing-button-primary" to="/">Browse products</Link>
  </section>;

  return <section className="checkout-page">
    <Link className="checkout-back" to="/cart">← Back to cart</Link>
    <div className="checkout-page-header">
      <p className="eyebrow">SECURE CHECKOUT</p>
      <h1>Choose delivery & transport</h1>
      <p>Set the destination, compare verified carriers and storage services, then confirm one M-Pesa prompt per seller.</p>
    </div>
    {error && <p className="notice error" role="alert">{Array.isArray(error) ? error.join(" ") : error}</p>}
    <form className="new-checkout-layout" onSubmit={placeOrders}>
      <div className="new-checkout-main">
        <section className="card destination-card">
          <div className="section-heading"><div><p className="eyebrow">DELIVERY DESTINATION</p><h2>Where should we deliver?</h2></div></div>
          <div className="destination-tabs" role="tablist" aria-label="Destination input method">
            <button type="button" className={locationMode === "map" ? "active" : ""} onClick={() => setLocationMode("map")}>Choose on map</button>
            <button type="button" className={locationMode === "address" ? "active" : ""} onClick={() => setLocationMode("address")}>Enter address & coordinates</button>
          </div>
          {locationMode === "map" ? <>
            <p className="muted">Click the map to set your delivery pin. Add the address details below to help the carrier find you.</p>
            <div className="destination-map">
              <MapContainer center={hasDestinationPin ? [destination.latitude, destination.longitude] : defaultMapCenter} zoom={hasDestinationPin ? 12 : 6} scrollWheelZoom={false}>
                <TileLayer attribution='&copy; OpenStreetMap' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
                {hasDestinationPin && <MapDestinationPicker position={[destination.latitude, destination.longitude]} onChange={setPin} />}
                {!hasDestinationPin && <MapDestinationPicker position={defaultMapCenter} onChange={setPin} />}
              </MapContainer>
            </div>
            <p className="muted destination-coordinates">{hasDestinationPin ? `Pin: ${destination.latitude.toFixed(5)}, ${destination.longitude.toFixed(5)}` : "No pin selected yet."}</p>
          </> : <div className="destination-coordinate-fields">
            <p className="muted">Enter a delivery address and its map coordinates so we can calculate a route and compare transport rates.</p>
            <label>Latitude<input type="number" step="any" min="-90" max="90" value={latitude} onChange={(event) => { setLatitude(event.target.value); setHasDestinationPin(true); }} required /></label>
            <label>Longitude<input type="number" step="any" min="-180" max="180" value={longitude} onChange={(event) => { setLongitude(event.target.value); setHasDestinationPin(true); }} required /></label>
          </div>}
          <div className="destination-address-fields">
            <label>County<input value={county} onChange={(event) => setCounty(event.target.value)} placeholder="e.g. Kiambu" /></label>
            <label>Town / area<input value={town} onChange={(event) => setTown(event.target.value)} placeholder="e.g. Thika" /></label>
            <label>Estate, street, or delivery instructions<input value={deliveryAddress} onChange={(event) => setDeliveryAddress(event.target.value)} placeholder="Building, road, or nearby landmark" /></label>
          </div>
        </section>

        <section className="card carrier-selection">
          <div className="section-heading"><div><p className="eyebrow">TRANSPORT OPTIONS</p><h2>Choose a carrier for each seller</h2></div></div>
          {!hasDestinationPin && <p className="muted">Choose a delivery location to find matching carriers and estimates.</p>}
          {offersLoading && <p className="muted">Finding verified carriers and estimating routes…</p>}
          {sellers.map((seller) => <div className="seller-carrier-group" key={seller.key}>
            <h3>{seller.name}</h3>
            <p className="muted">{seller.products.length} product{seller.products.length === 1 ? "" : "s"} · one shipment choice and payment prompt for this seller</p>
            {hasDestinationPin && !offersLoading && !(offers[seller.key] || []).length && <p className="notice">No verified vehicle matches all items for this seller. You can continue without pre-selecting a carrier; the delivery job will remain open for verified transporters.</p>}
            <div className="transport-grid checkout-transport-grid">{(offers[seller.key] || []).map((vehicle) => <article className={`card carrier-card ${String(selectedVehicles[seller.key]) === String(vehicle.id) ? "carrier-selected" : ""}`} key={vehicle.id}>
              <div className="carrier-icon">{vehicle.kind === "boda" ? "🏍️" : vehicle.kind === "lorry" ? "🚛" : "🚚"}</div>
              <div className="carrier-heading"><div><h4>{vehicle.transporter_name}</h4><p>{vehicle.transporter_county || "Kenya"} · {vehicle.kind} · {vehicle.plate}</p></div><span className="carrier-rating">★ {vehicle.transporter_rating ? Number(vehicle.transporter_rating).toFixed(1) : "New"} <small>{vehicle.review_count ? `(${vehicle.review_count})` : ""}</small></span></div>
              <div className="capacity-line"><span>Capacity</span><strong>{Number(vehicle.capacity_kg).toLocaleString()} kg</strong><span>Rate</span><strong>KES {vehicle.rate_per_km}/km</strong></div>
              <div className="match-line"><span>Estimated delivery</span><strong>KES {vehicle.estimated_fee}</strong><small>Combined estimate · {Number(vehicle.distance_km).toFixed(1)} km across pickup routes</small></div>
              <div className="service-tags">{vehicle.services.map((service) => <span key={service}>{serviceNames[service] || service}</span>)}</div>
              {vehicle.service_notes && <p className="carrier-notes">{vehicle.service_notes}</p>}
              <div className="button-row">
                <button type="button" onClick={() => setSelectedVehicles({ ...selectedVehicles, [seller.key]: vehicle.id })}>{String(selectedVehicles[seller.key]) === String(vehicle.id) ? "Selected" : "Choose service"}</button>
                <button type="button" className="button-secondary" onClick={() => startCarrierChat(vehicle)}>Message</button>
              </div>
              <div className="carrier-contact-links">
                {vehicle.transporter_phone && <a href={`tel:${vehicle.transporter_phone}`}>Call carrier</a>}
                {vehicle.transporter_email && <a href={`mailto:${vehicle.transporter_email}`}>Email carrier</a>}
              </div>
            </article>)}</div>
          </div>)}
        </section>

        <section className="card checkout-payment">
          <h2>M-Pesa payment</h2>
          <label>M-Pesa phone number<input type="tel" value={phone} onChange={(event) => setPhone(event.target.value)} placeholder="0712345678" autoComplete="tel" required /></label>
          <p className="muted checkout-security">You’ll receive one M-Pesa prompt per seller. Your M-Pesa PIN is entered on your phone and is never shared with this site.</p>
          {offersLoading && <p className="notice" role="status">Carrier rates are still loading. The order button will be ready when they finish.</p>}
          <button type="submit" disabled={submitting || offersLoading}>
            {submitting ? "Creating orders…" : offersLoading ? "Loading carrier options…" : `Place orders · KES ${(productSubtotal + deliveryEstimate).toFixed(2)} est.`}
          </button>
        </section>
      </div>

      <aside className="checkout-order-card card">
        <p className="eyebrow">ORDER SUMMARY</p>
        <h2>{products.length} item{products.length === 1 ? "" : "s"} from {sellers.length} seller{sellers.length === 1 ? "" : "s"}</h2>
        {products.map((product) => <div className="checkout-summary-product" key={product.id}>
          <strong>{product.name}</strong><small>{product.cartQuantity} {product.unit} · {product.farmer_name}</small>
          <span>KES {(Number(product.cartQuantity) * Number(product.unit_price)).toFixed(2)}</span>
        </div>)}
        <div className="checkout-cost-row"><span>Products</span><strong>KES {productSubtotal.toFixed(2)}</strong></div>
        <div className="checkout-cost-row"><span>Estimated delivery</span><strong>KES {deliveryEstimate ? deliveryEstimate.toFixed(2) : "—"}</strong></div>
        <div className="checkout-total"><span>Estimated total</span><strong>KES {(productSubtotal + deliveryEstimate).toFixed(2)}</strong><small>Final quote confirmed when orders are created. No platform fee.</small></div>
      </aside>
    </form>
  </section>;
}
