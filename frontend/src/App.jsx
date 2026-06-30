import React, { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";

const apiOrigin = import.meta.env.VITE_API_ORIGIN || "http://127.0.0.1:8000";
const streamOrigin = apiOrigin.replace(/^http/, "ws");

const initialMessages = [
  {
    id: "system-ready",
    role: "assistant",
    content: "Ready for a live DirectPass request.",
    includeInHistory: false,
  },
];

function App() {
  const [view, setView] = useState(initialView);
  const [messages, setMessages] = useState(initialMessages);
  const [draft, setDraft] = useState("");
  const [streamStatus, setStreamStatus] = useState("idle");
  const [previousResponseId, setPreviousResponseId] = useState(null);

  const latestAssistantText = useMemo(
    () =>
      messages
        .filter((message) => message.role === "assistant")
        .map((message) => message.content)
        .join("\n\n"),
    [messages],
  );

  useEffect(() => {
    if (view !== "chat") {
      return undefined;
    }

    const socket = new WebSocket(`${streamOrigin}/api/stream`);
    socket.onopen = () => setStreamStatus("connected");
    socket.onmessage = (event) => {
      const payload = JSON.parse(event.data);
      const text = extractAssistantText(payload);
      if (text) {
        setMessages((current) => appendAssistantDelta(current, text));
      }
    };
    socket.onerror = () => setStreamStatus("interrupted");
    socket.onclose = () => setStreamStatus((current) => (current === "interrupted" ? current : "closed"));

    return () => socket.close();
  }, [view]);

  function beginPkceFlow() {
    window.location.assign(`${apiOrigin}/api/auth/start`);
  }

  async function handleSubmit(event) {
    event.preventDefault();
    const prompt = draft.trim();
    if (!prompt) {
      return;
    }
    const userMessage = {
      id: `user-${Date.now()}`,
      role: "user",
      content: prompt,
    };
    const nextMessages = [
      ...messages,
      userMessage,
    ];
    setMessages(nextMessages);
    setDraft("");
    setStreamStatus("waiting");
    try {
      const response = await fetch(`${apiOrigin}/api/chat/stream`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          message: prompt,
          messages: nextMessages
            .filter((message) => message.includeInHistory !== false)
            .map(({ role, content }) => ({ role, content })),
          previous_response_id: previousResponseId,
        }),
      });
      if (!response.ok) {
        throw new Error(`chat stream failed: ${response.status}`);
      }
      const text = await response.text();
      for (const payload of parseSsePayloads(text)) {
        const responseId = extractCompletedResponseId(payload);
        if (responseId) {
          setPreviousResponseId(responseId);
        }
        const assistantText = extractAssistantText(payload);
        if (assistantText) {
          setMessages((current) => appendAssistantDelta(current, assistantText));
        }
      }
      setStreamStatus("complete");
    } catch (error) {
      setStreamStatus("interrupted");
      setMessages((current) =>
        appendAssistantDelta(current, error instanceof Error ? error.message : "chat stream failed"),
      );
    }
  }

  if (view === "login") {
    return (
      <main className="app-shell login-view">
        <section className="login-panel" aria-label="Login Screen">
          <p className="eyebrow">DirectPass</p>
          <h1>Connect ChatGPT</h1>
          <button className="primary-action" type="button" onClick={beginPkceFlow}>
            Connect ChatGPT Account
          </button>
          <button className="secondary-action" type="button" onClick={() => setView("chat")}>
            Open chatbox
          </button>
        </section>
      </main>
    );
  }

  return (
    <main className="app-shell chat-view">
      <section className="chat-layout" aria-label="Chatbox View">
        <header className="chat-header">
          <div>
            <p className="eyebrow">DirectPass</p>
            <h1>Chatbox</h1>
          </div>
          <span className={`stream-pill ${streamStatus}`}>{streamStatus}</span>
        </header>

        <section className="transcript" aria-label="Streaming text panel">
          {messages.map((message) => (
            <article className={`message ${message.role}`} key={message.id}>
              <span>{message.role}</span>
              <p>{message.content}</p>
            </article>
          ))}
        </section>

        <aside className="assistant-panel" aria-label="Live assistant response">
          <h2>Assistant stream</h2>
          <pre>{latestAssistantText}</pre>
        </aside>

        <form className="composer" onSubmit={handleSubmit}>
          <label htmlFor="chat-input">Message</label>
          <textarea
            id="chat-input"
            rows="3"
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
          />
          <button className="primary-action" type="submit">
            Send
          </button>
        </form>
      </section>
    </main>
  );
}

function initialView() {
  const params = new URLSearchParams(window.location.search);
  return params.get("view") === "chat" || params.get("connected") === "1" ? "chat" : "login";
}

function extractAssistantText(payload) {
  if (payload.event && payload.event !== "response.output_text.delta") {
    return "";
  }
  if (payload.type && payload.type !== "response.output_text.delta") {
    return "";
  }
  if (typeof payload.delta === "string") {
    return payload.delta;
  }
  if (!payload.event && !payload.type && typeof payload.text === "string") {
    return payload.text;
  }
  return "";
}

function parseSsePayloads(text) {
  return text
    .split(/\n\n+/)
    .map((eventText) => {
      const lines = eventText.split("\n");
      const event = lines
        .find((line) => line.startsWith("event:"))
        ?.slice(6)
        .trim();
      const data = lines
        .filter((line) => line.startsWith("data:"))
        .map((line) => line.slice(5).trimStart())
        .join("\n");
      return { event, data };
    })
    .filter(({ data }) => data)
    .map(({ event, data }) => {
      try {
        return { event, ...JSON.parse(data) };
      } catch {
        return { event, text: data };
      }
    });
}

function appendAssistantDelta(messages, text) {
  const last = messages[messages.length - 1];
  if (last?.role === "assistant") {
    return [
      ...messages.slice(0, -1),
      {
        ...last,
        content: `${last.content}${text}`,
      },
    ];
  }
  return [
    ...messages,
    {
      id: `assistant-${Date.now()}`,
      role: "assistant",
      content: text,
    },
  ];
}

function extractCompletedResponseId(payload) {
  if (payload.event !== "response.completed" && payload.type !== "response.completed") {
    return "";
  }
  const response = payload.response;
  if (response && typeof response.id === "string") {
    return response.id;
  }
  return typeof payload.id === "string" ? payload.id : "";
}

createRoot(document.getElementById("root")).render(<App />);

export default App;
