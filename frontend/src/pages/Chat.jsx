import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import api from "../api";
import { useAuth } from "../AuthContext";

export default function Chat() {
  const { user } = useAuth();
  const { threadId } = useParams();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const [threads, setThreads] = useState([]);
  const [messages, setMessages] = useState([]);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const bottomRef = useRef(null);
  const selected = threads.find((thread) => String(thread.id) === String(threadId));
  const carrierFilter = params.get("filter") === "carriers";
  const visibleThreads = carrierFilter
    ? threads.filter((thread) => thread.counterpart_role.toLowerCase().includes("transporter"))
    : threads;

  const loadThreads = async () => {
    try {
      const { data } = await api.get("/chat-threads/");
      setThreads(data);
    } catch (e) { setError(e.response?.data?.detail || "Could not load conversations."); }
  };

  useEffect(() => {
    loadThreads();
    const produceId = params.get("produce");
    const vehicleId = params.get("vehicle");
    const counterpartId = params.get("counterpart_id");
    if (!counterpartId) return;
    api.post("/chat-threads/", {
      counterpart_id: counterpartId,
      ...(produceId ? { produce_id: produceId } : {}),
      ...(vehicleId ? { vehicle_id: vehicleId } : {}),
    }).then(({ data }) => navigate(`/chat/${data.id}`, { replace: true }))
      .catch((e) => setError(e.response?.data?.detail || "Could not open this conversation."));
  }, []);

  useEffect(() => {
    if (!threadId) {
      setMessages([]);
      return undefined;
    }
    let active = true;
    const loadMessages = async () => {
      try {
        const { data } = await api.get(`/chat-threads/${threadId}/messages/`);
        if (active) setMessages(data);
      } catch (e) {
        if (active) setError(e.response?.data?.detail || "Could not load messages.");
      }
    };
    loadMessages();
    const timer = window.setInterval(loadMessages, 2500);
    return () => { active = false; window.clearInterval(timer); };
  }, [threadId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const send = async (event) => {
    event.preventDefault();
    if (!draft.trim() || busy || !threadId) return;
    setBusy(true);
    try {
      await api.post(`/chat-threads/${threadId}/messages/`, { body: draft.trim() });
      setDraft("");
      await Promise.all([loadThreads(), api.get(`/chat-threads/${threadId}/messages/`).then((r) => setMessages(r.data))]);
      setError("");
    } catch (e) { setError(e.response?.data?.body?.[0] || e.response?.data?.detail || "Message could not be sent."); }
    finally { setBusy(false); }
  };

  return <section className="chat-shell">
    <aside className="chat-sidebar">
      <div className="chat-sidebar-heading"><p className="eyebrow">SHAMBAROUTE INBOX</p><h1>Messages</h1><p className="muted">Buyer, supplier and carrier chats</p></div>
      <div className="chat-filter-tabs"><button className={!carrierFilter ? "active" : ""} onClick={() => navigate("/chat")}>All messages</button><button className={carrierFilter ? "active" : ""} onClick={() => navigate("/chat?filter=carriers")}>Transporters</button></div>
      {visibleThreads.map((thread) => <button className={`thread-item ${String(thread.id) === String(threadId) ? "selected" : ""}`} key={thread.id} onClick={() => navigate(`/chat/${thread.id}${carrierFilter ? "?filter=carriers" : ""}`)}>
        <span className="avatar">{thread.counterpart_name?.slice(0, 1).toUpperCase()}</span>
        <span className="thread-preview"><strong>{thread.counterpart_name}</strong><small>{thread.produce_name || thread.vehicle_label || thread.counterpart_role}</small><small className="muted">{thread.last_message}</small></span>
      </button>)}
      {!visibleThreads.length && <p className="empty-note">{carrierFilter ? "No carrier conversations yet. Browse transport services to start one." : "Start a conversation from a product listing or transport service."}</p>}
      <button className="button-secondary" onClick={() => navigate("/transport")}>Browse transporters</button>
    </aside>
    <div className="chat-main">
      {selected ? <>
        <header className="chat-header"><div className="avatar">{selected.counterpart_name?.slice(0, 1).toUpperCase()}</div><div><strong>{selected.counterpart_name}</strong><p>{selected.counterpart_role}{selected.counterpart_verified ? " · Verified" : ""}{selected.produce_name ? ` · ${selected.produce_name}` : ""}{selected.vehicle_label ? ` · ${selected.vehicle_label}` : ""}</p></div></header>
        <div className="chat-messages">
          {messages.map((message) => <div key={message.id} className={`chat-bubble ${message.sender === user.id ? "outgoing" : "incoming"}`}><small>{message.sender_name}</small><p>{message.body}</p><time>{new Date(message.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</time></div>)}
          <div ref={bottomRef} />
        </div>
        {error && <p className="error chat-error">{error}</p>}
        <form className="chat-compose" onSubmit={send}><input aria-label="Message" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Write a message..." maxLength={2000} /><button disabled={busy || !draft.trim()}>{busy ? "Sending..." : "Send"}</button></form>
        <p className="chat-refresh-note">Messages refresh automatically every few seconds.</p>
      </> : <div className="chat-empty"><span>✉</span><h2>Your conversations</h2><p>Select a conversation or start one from a product or transport listing.</p></div>}
    </div>
  </section>;
}
