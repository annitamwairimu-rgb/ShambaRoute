import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, Navigate } from "react-router-dom";
import api from "../api";
import { useAuth } from "../AuthContext";
import { fallbackProductImage } from "../productImages";

export default function OrderHistory() {
  const { user } = useAuth();
  const [orders, setOrders] = useState([]);
  const [phone, setPhone] = useState(user.phone || "");
  const [filter, setFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const [paying, setPaying] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [imageWarning, setImageWarning] = useState(false);
  const [productImages, setProductImages] = useState({});

  const loadOrders = useCallback(async (showLoading = true) => {
    if (showLoading) setLoading(true);
    try {
      const { data } = await api.get("/orders/");
      setOrders(data);
      setError("");
    } catch (loadError) {
      setError(loadError.response?.data?.detail || "Could not load your order history.");
    } finally {
      if (showLoading) setLoading(false);
    }
  }, []);

  useEffect(() => { loadOrders(); }, [loadOrders]);

  useEffect(() => {
    const productIds = [...new Set(orders
      .map((order) => String(order.produce))
      .filter((id) => !Object.prototype.hasOwnProperty.call(productImages, id)))];
    if (!productIds.length) return undefined;

    let active = true;
    Promise.allSettled(productIds.map((id) => api.get(`/produce/${id}/`))).then((results) => {
      if (!active) return;
      const updates = {};
      let failed = false;
      results.forEach((result, index) => {
        const id = productIds[index];
        if (result.status === "rejected") {
          failed = true;
          updates[id] = "";
        } else {
          const product = result.value.data;
          updates[id] = product.images?.[0]?.photo || product.photo_url || "";
        }
      });
      setProductImages((current) => ({ ...current, ...updates }));
      setImageWarning(failed);
    });
    return () => { active = false; };
  }, [orders, productImages]);

  const filteredOrders = useMemo(() => orders.filter((order) => {
    if (filter === "pending") return order.payment_status !== "paid" && order.status !== "cancelled";
    if (filter === "paid") return order.payment_status === "paid";
    if (filter === "delivered") return order.status === "delivered";
    return true;
  }), [orders, filter]);

  if (user.role !== "buyer") return <Navigate to="/" replace />;

  const pay = async (order) => {
    const batch = order.payment_batch;
    const key = batch?.id ? `batch-${batch.id}` : `order-${order.id}`;
    setPaying(key);
    setError("");
    setNotice("");
    try {
      const response = batch?.id
        ? await api.post("/orders/pay-shipment/", { batch_id: batch.id, phone_number: phone })
        : await api.post(`/orders/${order.id}/pay/`, { phone_number: phone });
      setNotice(response.data.detail || "M-Pesa prompt sent.");
      await loadOrders(false);
    } catch (paymentError) {
      setError(paymentError.response?.data?.detail || paymentError.response?.data?.phone_number
        || "M-Pesa payment could not be started.");
      await loadOrders(false);
    } finally {
      setPaying("");
    }
  };

  const pendingCount = orders.filter(
    (order) => order.payment_status !== "paid" && order.status !== "cancelled",
  ).length;
  const paidCount = orders.filter((order) => order.payment_status === "paid").length;
  const shownBatches = new Set();

  return <section className="checkout-page order-history-page">
    <Link className="checkout-back" to="/">← Back to marketplace</Link>
    <div className="checkout-page-header">
      <p className="eyebrow">BUYER ACCOUNT</p>
      <h1>Order & payment history</h1>
      <p>Review pending payments, paid orders, delivery progress, and completed purchases.</p>
    </div>
    <div className="order-history-counts">
      <span className="card"><small>All orders</small><strong>{orders.length}</strong></span>
      <span className="card"><small>Pending payment</small><strong>{pendingCount}</strong></span>
      <span className="card"><small>Paid</small><strong>{paidCount}</strong></span>
    </div>
    {notice && <p className="notice" role="status">{notice}</p>}
    {error && <p className="notice error" role="alert">{error}</p>}
    {imageWarning && <p className="muted">Some older product photos are no longer available.</p>}
    <section className="card order-history-list">
      <div className="order-history-toolbar">
        <h2>Your orders</h2>
        <label>Payment phone
          <input type="tel" value={phone} onChange={(event) => setPhone(event.target.value)} placeholder="0712345678" />
        </label>
        <label>Show
          <select value={filter} onChange={(event) => setFilter(event.target.value)}>
            <option value="all">All history</option>
            <option value="pending">Pending payment</option>
            <option value="paid">Paid</option>
            <option value="delivered">Delivered</option>
          </select>
        </label>
      </div>
      {loading ? <p className="muted">Loading order history…</p> : filteredOrders.length === 0 ? (
        <p className="muted">{orders.length ? "No orders match this filter." : "Your orders and payment history will appear here."}</p>
      ) : filteredOrders.map((order) => {
        const batch = order.payment_batch;
        const batchAlreadyShown = batch?.id && shownBatches.has(batch.id);
        if (batch?.id) shownBatches.add(batch.id);
        const key = batch?.id ? `batch-${batch.id}` : `order-${order.id}`;
        const canPay = order.payment_status !== "paid" && order.status !== "cancelled";
        const buttonDisabled = paying === key || order.payment_status === "initiated";
        const imageSource = order.product_image || productImages[String(order.produce)] || fallbackProductImage(order.produce_name);
        return <article className="order-history-item" key={order.id}>
          <div className="order-history-item-heading">
            {imageSource && <img src={imageSource} alt={order.produce_name} />}
            <div className="order-history-product-title"><p className="eyebrow">ORDER #{order.id}</p><h3>{order.produce_name}</h3></div>
            <span className={`status-pill status-${order.status}`}>{order.status.replace("_", " ")}</span>
          </div>
          <p className="muted">{order.quantity} {order.unit} · Seller: {order.seller_name}</p>
          <div className="order-history-payment">
            <span>Products KES {order.total_price} + delivery KES {order.delivery_fee}</span>
            <strong>Total KES {order.total_due}</strong>
          </div>
          <p className="order-history-status">
            Payment: <strong>{order.payment_status.replace("_", " ")}</strong>
            {order.payment_status === "failed" && " · Payment did not complete; delivery waits for payment."}
            {order.settlement && ` · Settlement ${order.settlement.status}`}
            {order.delivery_code && ` · Handover code ${order.delivery_code}`}
          </p>
          {batch?.id && batchAlreadyShown && canPay && <p className="muted">Included in the same seller shipment payment.</p>}
          {canPay && !batchAlreadyShown && <button
            className="button-secondary"
            disabled={buttonDisabled}
            onClick={() => pay(order)}
          >
            {paying === key ? "Sending prompt…" : order.payment_status === "initiated" ? "Prompt sent" : batch?.id ? "Pay seller shipment" : "Pay with M-Pesa"}
          </button>}
        </article>;
      })}
      {!loading && orders.some((order) => order.payment_status === "initiated")
        && <button className="text-button" onClick={() => loadOrders()}>Refresh payment status</button>}
    </section>
  </section>;
}
