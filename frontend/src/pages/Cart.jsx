import { useEffect, useState } from "react";
import { Link, Navigate } from "react-router-dom";
import api from "../api";
import { readCart, writeCart } from "../cart";
import { useAuth } from "../AuthContext";

const integerUnits = ["piece", "pair", "set", "pack", "sack", "crate", "box", "jar"];

export default function Cart() {
  const { user } = useAuth();
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    const cart = readCart();
    if (!cart.length) {
      setItems([]);
      setLoading(false);
      return () => { active = false; };
    }

    api.get("/produce/", { params: { ids: cart.map((entry) => entry.produce).join(",") } })
      .then(({ data }) => {
        if (active) {
          const productsById = new Map(data.map((product) => [String(product.id), product]));
          const cartItems = cart.map((entry) => ({
            ...entry,
            product: productsById.get(String(entry.produce)) || null,
          }));
          setItems(cartItems);
          if (cartItems.some((item) => !item.product)) {
            setError("Some saved listings are no longer available. Remove them to continue.");
          }
        }
      })
      .catch(() => {
        if (active) setError("Could not load cart products. Check your connection and refresh.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, []);

  if (user.role !== "buyer") return <Navigate to="/" replace />;

  const persist = (next) => {
    setItems(next);
    writeCart(next.map(({ produce, quantity }) => ({ produce, quantity })));
  };
  const remove = (produce) => persist(items.filter((item) => String(item.produce) !== String(produce)));
  const updateQuantity = (produce, quantity) => {
    const next = items.map((item) => String(item.produce) === String(produce) ? { ...item, quantity } : item);
    persist(next);
  };
  const total = items.reduce((sum, item) => {
    if (!item.product) return sum;
    return sum + Number(item.quantity) * Number(item.product.unit_price);
  }, 0);

  return <section className="checkout-page">
    <Link className="checkout-back" to="/">← Back to marketplace</Link>
    <div className="checkout-page-header">
      <p className="eyebrow">YOUR CART</p>
      <h1>Review your items</h1>
      <p>Update quantities or remove items before choosing a delivery destination and transport service.</p>
    </div>
    {error && <p className="notice error" role="alert">{error}</p>}
    {loading ? <p className="muted">Loading your cart…</p> : items.length === 0 && error ? (
      <div className="card cart-empty"><p className="muted">Your saved items could not be loaded.</p></div>
    ) : items.length === 0 ? (
      <div className="card cart-empty"><h2>Your cart is empty</h2><p className="muted">Add products from the marketplace to start an order.</p><Link className="landing-button landing-button-primary" to="/">Browse products</Link></div>
    ) : <>
      <div className="cart-list">{items.map((item) => <article className="card cart-item" key={item.produce}>
        {item.product?.photo_url && <img src={item.product.photo_url} alt="" />}
        <div className="cart-item-details">
          <h2>{item.product?.name || "Unavailable listing"}</h2>
          <p className="muted">{item.product ? `Sold by ${item.product.farmer_name} · KES ${item.product.unit_price} / ${item.product.unit}` : "This listing could not be loaded."}</p>
          {item.product && <label>Quantity ({item.product.unit})
            <input type="number" min={integerUnits.includes(item.product.unit) ? "1" : "0.1"} step={integerUnits.includes(item.product.unit) ? "1" : "0.1"} max={item.product.quantity} value={item.quantity} onChange={(event) => updateQuantity(item.produce, event.target.value)} />
          </label>}
        </div>
        <div className="cart-item-actions">
          {item.product && <strong>KES {(Number(item.quantity) * Number(item.product.unit_price)).toFixed(2)}</strong>}
          <button type="button" className="button-secondary" onClick={() => remove(item.produce)}>Remove</button>
        </div>
      </article>)}</div>
      <div className="cart-footer card">
        <span><small>Product subtotal (delivery calculated at checkout)</small><strong>KES {total.toFixed(2)}</strong></span>
        <Link className="landing-button landing-button-primary" to="/checkout" state={{ items: items.map(({ produce, quantity }) => ({ produce, quantity })) }}>Choose destination & transport</Link>
      </div>
    </>}
  </section>;
}
