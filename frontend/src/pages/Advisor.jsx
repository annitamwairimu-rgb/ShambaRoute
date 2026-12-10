import { useState } from "react";
import api from "../api";
import { useAuth } from "../AuthContext";

const suggestedQuestions = {
  farmer: [
    "What are the current listing prices for tomatoes?",
    "How can I improve my product listing?",
    "What is the status of my latest orders?",
  ],
  manufacturer: [
    "What are the current listing prices?",
    "How can I improve my product listing?",
    "What is the status of my latest orders?",
  ],
  buyer: [
    "Which sellers have tomatoes in stock?",
    "What is the status of my latest orders?",
    "How do I choose transport?",
  ],
  transporter: [
    "Show open jobs that fit my vehicle",
    "What is the status of my assigned deliveries?",
    "How does the delivery code work?",
  ],
  admin: [
    "How do ShambaRoute listing prices work?",
    "How does the delivery code work?",
    "Can you help with a dispute?",
  ],
};

export default function Advisor() {
  const { user } = useAuth();
  const [language, setLanguage] = useState("en");
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState([]);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");

  const ask = async (value) => {
    const text = value.trim();
    if (!text || sending) return;
    setMessages((current) => [...current, { role: "user", text }]);
    setQuestion("");
    setSending(true);
    setError("");
    try {
      const { data } = await api.post("/advisor/", { question: text, language });
      setMessages((current) => [...current, {
        role: "advisor",
        text: data.answer,
        sources: data.sources,
        language,
      }]);
    } catch (requestError) {
      setError(requestError.response?.data?.question?.[0]
        || requestError.response?.data?.detail
        || "The advisor could not answer right now. Please try again.");
    } finally {
      setSending(false);
    }
  };

  const prompts = suggestedQuestions[user.role] || suggestedQuestions.buyer;

  return (
    <div className="advisor-page">
      <section className="advisor-hero">
        <div>
          <p className="eyebrow">SHAMBAROUTE · TRUSTED ADVISOR</p>
          <h1>Practical answers, grounded in your platform.</h1>
          <p>Ask about listings, orders, stock, and transport. The advisor only uses ShambaRoute records and clearly says when it cannot verify an answer.</p>
        </div>
        <label className="advisor-language">
          Response language
          <select value={language} onChange={(event) => setLanguage(event.target.value)} aria-label="Response language">
            <option value="en">English</option>
            <option value="sw">Kiswahili</option>
          </select>
        </label>
      </section>

      <section className="advisor-panel" aria-label="Advisor conversation">
        <div className="advisor-intro">
          <strong>ShambaRoute Advisor</strong>
          <p className="muted">A guided platform assistant — not a human expert or a generative AI model.</p>
        </div>
        {messages.length === 0 ? (
          <div className="advisor-suggestions">
            <p>Try one of these questions:</p>
            {prompts.map((prompt) => (
              <button className="advisor-suggestion" key={prompt} onClick={() => ask(prompt)} disabled={sending}>
                {prompt}
              </button>
            ))}
          </div>
        ) : (
          <div className="advisor-messages" aria-live="polite">
            {messages.map((message, index) => (
              <article className={`advisor-message ${message.role}`} key={`${message.role}-${index}`}>
                <strong>{message.role === "user" ? "You" : "Advisor"}</strong>
                <p>{message.text}</p>
                {message.sources?.length > 0 && (
                  <small>{message.language === "sw" ? "Imetokana na: " : "Based on: "}{message.sources.join(" · ")}</small>
                )}
              </article>
            ))}
            {sending && <p className="muted advisor-loading">Checking ShambaRoute records…</p>}
          </div>
        )}
        {error && <p className="error advisor-error" role="alert">{error}</p>}
        <form className="advisor-compose" onSubmit={(event) => { event.preventDefault(); ask(question); }}>
          <input
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            placeholder={language === "sw" ? "Uliza swali kuhusu ShambaRoute..." : "Ask about ShambaRoute..."}
            aria-label="Ask the ShambaRoute advisor"
            maxLength={500}
            disabled={sending}
          />
          <button type="submit" disabled={sending || !question.trim()}>
            {sending ? "Checking…" : "Ask"}
          </button>
        </form>
        <p className="advisor-privacy">Don't enter passwords, payment PINs, one-time codes, or private contact details. The advisor doesn't use weather forecasts, guarantee prices or profits, or resolve disputes.</p>
      </section>
    </div>
  );
}
