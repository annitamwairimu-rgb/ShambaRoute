import { Link } from "react-router-dom";

const participants = [
  {
    number: "01",
    title: "Farmers & producers",
    description: "List available produce, quantities, and pickup locations, then connect directly with buyers.",
    label: "Bring your harvest to market",
  },
  {
    number: "02",
    title: "Buyers",
    description: "Browse local listings, place direct orders, and authorize payment with an M-Pesa prompt.",
    label: "Source with confidence",
  },
  {
    number: "03",
    title: "Transport partners",
    description: "Find delivery jobs that fit your vehicle and capacity, with route details and an estimated fee.",
    label: "Put your vehicle to work",
  },
];

const steps = [
  ["01", "List and discover", "Producers share available goods and pickup locations. Buyers browse direct from local suppliers."],
  ["02", "Order and pay", "Buyers place an order and authorize payment through an M-Pesa prompt on their phone."],
  ["03", "Coordinate delivery", "Supplier confirmation creates a delivery job with route distance and an estimated transport fee. A handover code confirms receipt."],
];

export default function Landing() {
  return (
    <div className="landing-page">
      <section className="landing-hero">
        <div className="landing-hero-copy">
          <p className="landing-eyebrow"><span aria-hidden="true" /> KENYA'S FARM-TO-MARKET NETWORK</p>
          <h1>From farm to market on a <em>clearer route.</em></h1>
          <p className="landing-lede">
            ShambaRoute connects Kenyan producers directly with commercial buyers and transporters,
            bringing orders, M-Pesa payments, and delivery coordination into one place.
          </p>
          <div className="landing-actions">
            <Link className="landing-button landing-button-primary" to="/register">
              Get started <span aria-hidden="true">→</span>
            </Link>
            <Link className="landing-button landing-button-secondary" to="/login">
              Explore the marketplace
            </Link>
          </div>
          <div className="landing-assurance">
            <span className="assurance-mark" aria-hidden="true">✓</span>
            <span>Direct orders. Clear delivery details. A code to confirm handover.</span>
          </div>
        </div>
        <div className="landing-hero-visual">
          <img
            src="/product-images/vegetable-market.jpg"
            alt="Fresh produce ready for market"
          />
          <div className="landing-image-shade" />
          <div className="landing-image-caption">
            <span className="caption-dot" />
            <span>From farm pickup to buyer handover</span>
          </div>
          <div className="landing-floating-card">
            <span className="floating-icon" aria-hidden="true">↗</span>
            <div>
              <strong>Every step, connected.</strong>
              <span>Produce · payment · delivery</span>
            </div>
          </div>
        </div>
        <div className="landing-hero-index" aria-hidden="true">01 / 03</div>
      </section>

      <section className="landing-value-strip" aria-label="ShambaRoute marketplace">
        <span>BUILT FOR THE PEOPLE WHO</span>
        <strong>GROW</strong><i />
        <strong>MAKE</strong><i />
        <strong>BUY</strong><i />
        <strong>MOVE GOODS</strong>
      </section>

      <section className="landing-section landing-process" id="how-it-works">
        <div className="landing-section-heading">
          <div>
            <p className="landing-eyebrow">A CLEARER FARM-TO-MARKET FLOW</p>
            <h2>From listing to confirmed handover.</h2>
          </div>
          <p>Keep buyers, producers, and transport partners aligned from order to delivery.</p>
        </div>
        <div className="landing-step-grid">
          {steps.map(([number, title, description]) => (
            <article className="landing-step" key={number}>
              <span className="landing-step-number">{number}</span>
              <h3>{title}</h3>
              <p>{description}</p>
              <span className="landing-step-rule" />
            </article>
          ))}
        </div>
      </section>

      <section className="landing-audience" id="roles">
        <div className="landing-audience-intro">
          <p className="landing-eyebrow">ONE NETWORK. EVERY SIDE OF THE JOURNEY.</p>
          <h2>More value for every part of the chain.</h2>
          <p>Connect the people who grow, buy, and move Kenyan goods, with clearer order and delivery information along the way.</p>
        </div>
        <div className="landing-role-list">
          {participants.map((participant) => (
            <article className="landing-role" key={participant.number}>
              <span className="landing-role-number">{participant.number}</span>
              <div className="landing-role-copy">
                <h3>{participant.title}</h3>
                <p>{participant.description}</p>
              </div>
              <span className="landing-role-label">{participant.label}</span>
              <span className="landing-role-arrow" aria-hidden="true">↗</span>
            </article>
          ))}
        </div>
      </section>

      <section className="landing-cta">
        <div>
          <p className="landing-eyebrow">YOUR NEXT CONNECTION STARTS HERE</p>
          <h2>Bring your next order onto a clearer route.</h2>
          <p>Create an account to list, source, or deliver goods with ShambaRoute.</p>
        </div>
        <Link className="landing-button landing-button-cream" to="/register">
          Join ShambaRoute <span aria-hidden="true">→</span>
        </Link>
      </section>

      <footer className="landing-footer">
        <span className="footer-brand"><span className="footer-brand-mark">S</span> ShambaRoute</span>
        <span>Connecting Kenyan producers, buyers, and transport partners.</span>
        <Link to="/login">Sign in <span aria-hidden="true">→</span></Link>
      </footer>
    </div>
  );
}
