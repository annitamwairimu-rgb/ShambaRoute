import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import api from "../api";

const categoryNames = {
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

export default function SellerDirectory() {
  const navigate = useNavigate();
  const [products, setProducts] = useState([]);
  const [search, setSearch] = useState("");
  const [county, setCounty] = useState("");
  const [verifiedOnly, setVerifiedOnly] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api.get("/produce/", { params: { name: search, county } })
      .then((response) => {
        setProducts(response.data);
        setError("");
      })
      .catch(() => setError("Could not load sellers. Please try again."));
  }, [search, county]);

  const filtered = products.filter((product) => !verifiedOnly || product.farmer_verified);
  const sellers = Object.values(filtered.reduce((groups, product) => {
    if (!groups[product.farmer_id]) groups[product.farmer_id] = { seller: product, products: [] };
    groups[product.farmer_id].products.push(product);
    return groups;
  }, {})).sort((a, b) => Number(b.seller.farmer_verified) - Number(a.seller.farmer_verified)
    || (b.seller.farmer_rating || 0) - (a.seller.farmer_rating || 0));

  return <div className="dashboard-stack">
    <section className="seller-directory-hero">
      <div><p className="eyebrow">SHAMBAROUTE SUPPLIER DIRECTORY</p><h1>Meet Kenya's farmers and makers.</h1>
        <p>Browse their products, check verification and reviews, then contact a seller directly.</p></div>
      <button className="button-secondary" onClick={() => navigate("/")}>Back to marketplace</button>
    </section>
    <section className="card search-panel">
      <div className="search-fields">
        <input aria-label="Search seller products" placeholder="Search products, fabrics, footwear..." value={search} onChange={(event) => setSearch(event.target.value)} />
        <input aria-label="Filter sellers by county" placeholder="County" value={county} onChange={(event) => setCounty(event.target.value)} />
        <label className="checkbox-label"><input type="checkbox" checked={verifiedOnly} onChange={(event) => setVerifiedOnly(event.target.checked)} /> Verified sellers</label>
      </div>
    </section>
    {error && <div className="notice error">{error}</div>}
    <section>
      <div className="section-heading"><div><p className="eyebrow">LOCAL SELLERS</p><h2>Browse sellers</h2></div><span className="muted">{sellers.length} sellers</span></div>
      {!sellers.length && !error && <div className="card"><p className="muted">No sellers match the current filters.</p></div>}
      <div className="seller-directory">
        {sellers.map(({ seller, products: sellerProducts }) => <article className="card seller-card" key={seller.farmer_id}>
          <div className="seller-card-head">
            <div className="avatar">{seller.farmer_name.slice(0, 1).toUpperCase()}</div>
            <div><h3>{seller.farmer_name}</h3><p>{seller.farmer_county || "Kenya"} · {seller.supplier_type}</p></div>
            {seller.farmer_verified ? <span className="verified-badge">✓ Verified</span> : <span className="unverified">Not verified</span>}
          </div>
          <p className="seller-rating">★ {seller.farmer_rating ? Number(seller.farmer_rating).toFixed(1) : "New"} · {seller.farmer_review_count || 0} reviews</p>
          <div className="seller-products">
            {sellerProducts.map((product) => <div className="seller-product-row" key={product.id}>
              {(product.images?.[0]?.photo || product.photo_url) && <img src={product.images?.[0]?.photo || product.photo_url} alt={product.name} />}
              <div><strong>{product.name}</strong><small>{categoryNames[product.category] || product.category} · {product.quantity} {product.unit} available</small></div>
              <strong>KES {product.unit_price}/{product.unit}</strong>
            </div>)}
          </div>
          <button onClick={() => navigate(`/chat?produce=${sellerProducts[0].id}&counterpart_id=${seller.farmer_id}`)}>Message this seller</button>
        </article>)}
      </div>
    </section>
  </div>;
}
