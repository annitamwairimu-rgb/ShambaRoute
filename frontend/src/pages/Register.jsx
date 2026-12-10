import { useState } from "react";
import { useNavigate } from "react-router-dom";
import api from "../api";

export default function Register() {
  const navigate = useNavigate();
  const [form, setForm] = useState({
    username: "", password: "", role: "farmer", first_name: "", last_name: "", email: "",
    phone: "", county: "", landmark: "", latitude: "", longitude: "", business_name: "",
    entity_type: "", town: "", products_or_needs: "", capacity_or_volume: "",
  });
  const [error, setError] = useState("");
  const set = (key) => (event) => setForm({ ...form, [key]: event.target.value });

  const useLocation = () => navigator.geolocation.getCurrentPosition(
    (pos) => setForm((value) => ({ ...value, latitude: pos.coords.latitude, longitude: pos.coords.longitude })),
    () => setError("Could not get your location.")
  );

  const submit = async (event) => {
    event.preventDefault();
    try {
      await api.post("/auth/register/", form);
      navigate("/login");
    } catch (err) {
      setError(JSON.stringify(err.response?.data || "Registration failed"));
    }
  };

  return (
    <section className="card narrow">
      <h1>Register</h1>
      <form onSubmit={submit}>
        <input placeholder="Username" onChange={set("username")} />
        <input type="password" placeholder="Password (8+ characters)" onChange={set("password")} />
        <select value={form.role} onChange={set("role")}><option value="farmer">Farmer</option><option value="manufacturer">Manufacturer / artisan</option><option value="buyer">Buyer</option><option value="transporter">Transporter</option></select>
        <input placeholder="First name" value={form.first_name} onChange={set("first_name")} />
        <input placeholder="Last name" value={form.last_name} onChange={set("last_name")} />
        <input type="email" placeholder="Email" value={form.email} onChange={set("email")} />
        <input placeholder="Phone" onChange={set("phone")} />
        <input placeholder="County" onChange={set("county")} />
        <input placeholder="Landmark" onChange={set("landmark")} />
        {form.role === "buyer" && <>
          <input placeholder="Business name" value={form.business_name} onChange={set("business_name")} />
          <input placeholder="Buyer type (e.g. retailer, processor)" value={form.entity_type} onChange={set("entity_type")} />
          <input placeholder="Town" value={form.town} onChange={set("town")} />
          <textarea placeholder="Products you are looking to buy" value={form.products_or_needs} onChange={set("products_or_needs")} />
          <input placeholder="Typical order volume" value={form.capacity_or_volume} onChange={set("capacity_or_volume")} />
        </>}
        <button type="button" onClick={useLocation}>Use my GPS location</button>
        {form.latitude && <small>Location saved: {Number(form.latitude).toFixed(4)}, {Number(form.longitude).toFixed(4)}</small>}
        <button type="submit">Create account</button>
        <button type="button" onClick={() => navigate("/login")}>Log in</button>
      </form>
      {error && <p className="error">{error}</p>}
    </section>
  );
}
