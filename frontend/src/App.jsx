import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { apiOrigin, streamOrigin } from "./api";
import {
  ActivityPage,
  ChatPage,
  MemoryPage,
  PanelHeading,
  SkillsPage,
  StatusMetric,
  TaskDashboardPage,
} from "./components";
import "./styles.css";

const initialMessages = [
  {
    id: "system-ready",
    role: "assistant",
    content: "Ready for a live DirectPass request.",
    includeInHistory: false,
  },
];

const navigationItems = [
  { id: "chat", label: "Chat", eyebrow: "Live request", glyph: "C" },
  { id: "tasks", label: "Tasks", eyebrow: "Durable runs", glyph: "T" },
  { id: "memory", label: "Memory", eyebrow: "Pinned context", glyph: "M" },
  { id: "skills", label: "Skills", eyebrow: "Tool library", glyph: "S" },
  { id: "activity", label: "Activity", eyebrow: "Run status", glyph: "A" },
];

const shellButton =
  "inline-flex min-h-11 items-center justify-center rounded-lg px-4 text-sm font-extrabold transition focus:outline-none focus:ring-2 focus:ring-emerald-700 focus:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-70";
const primaryButton = `${shellButton} bg-emerald-800 text-white shadow-sm shadow-emerald-950/20 hover:bg-emerald-900`;
const secondaryButton = `${shellButton} border border-slate-200 bg-white text-slate-800 hover:border-emerald-200 hover:bg-emerald-50`;
const panelClass =
  "rounded-lg border border-slate-200 bg-white shadow-sm shadow-slate-900/5";

function App() {
  const [view, setView] = useState(initialView);
  const [authError, setAuthError] = useState(() => initialAuthError());
  const [activePage, setActivePage] = useState("chat");
  const [messages, setMessages] = useState(initialMessages);
  const [draft, setDraft] = useState("");
  const [streamStatus, setStreamStatus] = useState("idle");
  const [sendStatus, setSendStatus] = useState("idle");
  const [previousResponseId, setPreviousResponseId] = useState(null);
  const [taskMode, setTaskMode] = useState("research");
  const [taskSkillId, setTaskSkillId] = useState("");
  const [taskPrompt, setTaskPrompt] = useState("");
  const [tasks, setTasks] = useState([]);
  const [selectedTaskId, setSelectedTaskId] = useState(null);
  const [taskStatus, setTaskStatus] = useState("idle");
  const [chatSessions, setChatSessions] = useState([]);
  const [selectedSessionId, setSelectedSessionId] = useState(null);
  const [sessionStatus, setSessionStatus] = useState("idle");
  const [memories, setMemories] = useState([]);
  const [memoryDraft, setMemoryDraft] = useState("");
  const [memoryStatus, setMemoryStatus] = useState("idle");
  const submitInFlightRef = useRef(false);

  const isSending = ["sending", "waiting", "receiving"].includes(sendStatus);
  const sendStatusDetails = sendStatusCopy[sendStatus];
  const pageDetails =
    navigationItems.find((item) => item.id === activePage) ??
    navigationItems[0];

  useEffect(() => {
    if (view !== "app") {
      return undefined;
    }

    const socket = new WebSocket(`${streamOrigin}/api/stream`);
    socket.onopen = () => setStreamStatus("connected");
    socket.onmessage = (event) => {
      const payload = JSON.parse(event.data);
      const text = extractAssistantText(payload);
      if (text) {
        setSendStatus("receiving");
        setMessages((current) => appendAssistantDelta(current, text));
      }
    };
    socket.onerror = () => setStreamStatus("interrupted");
    socket.onclose = () =>
      setStreamStatus((current) =>
        current === "interrupted" ? current : "closed",
      );

    return () => socket.close();
  }, [view]);

  useEffect(() => {
    if (view !== "app" || activePage !== "tasks") {
      return undefined;
    }

    let cancelled = false;
    loadTasks(cancelled);
    const timer = window.setInterval(() => loadTasks(cancelled), 1500);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [view, activePage]);

  useEffect(() => {
    if (view !== "app") {
      return undefined;
    }

    loadChatSessions();
    loadMemories();
    return undefined;
  }, [view]);

  function beginPkceFlow() {
    window.location.assign(`${apiOrigin}/api/auth/start`);
  }

  function openApp() {
    setView("app");
    setActivePage("chat");
  }

  function handleLogout() {
    setView("login");
    setAuthError(null);
    setActivePage("chat");
    setMessages(initialMessages);
    setDraft("");
    setStreamStatus("idle");
    setSendStatus("idle");
    setPreviousResponseId(null);
    setTasks([]);
    setSelectedTaskId(null);
    setTaskSkillId("");
    setTaskStatus("idle");
    setChatSessions([]);
    setSelectedSessionId(null);
    setSessionStatus("idle");
    setMemories([]);
    setMemoryDraft("");
    setMemoryStatus("idle");
  }

  function resetRequestState() {
    submitInFlightRef.current = false;
    setSendStatus("idle");
    setStreamStatus("idle");
  }

  async function loadTasks(cancelled = false) {
    try {
      const response = await fetch(`${apiOrigin}/api/tasks`);
      if (!response.ok) {
        throw new Error(`task list failed: ${response.status}`);
      }
      const payload = await response.json();
      if (cancelled) {
        return;
      }
      const nextTasks = Array.isArray(payload.tasks) ? payload.tasks : [];
      setTasks(nextTasks);
      setSelectedTaskId((current) => current || nextTasks[0]?.id || null);
      setTaskStatus("loaded");
    } catch {
      if (!cancelled) {
        setTaskStatus("interrupted");
      }
    }
  }

  async function handleTaskSubmit(event) {
    event.preventDefault();
    const prompt = taskPrompt.trim();
    if (!prompt) {
      return;
    }
    setTaskStatus("creating");
    const response = await fetch(`${apiOrigin}/api/tasks`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({
        mode: taskSkillId ? "research" : taskMode,
        skill_id: taskSkillId || undefined,
        prompt,
        context: {
          previous_response_id: previousResponseId,
        },
      }),
    });
    const task = await response.json();
    setTaskPrompt("");
    setSelectedTaskId(task.id);
    setTasks((current) => [task, ...current.filter((item) => item.id !== task.id)]);
    setTaskStatus("created");
  }

  async function handleCancelTask(taskId) {
    await fetch(`${apiOrigin}/api/tasks/${taskId}/cancel`, { method: "POST" });
    await loadTasks(false);
  }

  function handleViewTaskArtifact(taskId) {
    window.open(`${apiOrigin}/api/tasks/${taskId}/artifact`, "_blank", "noopener");
  }

  async function handleDeleteTask(taskId) {
    const response = await fetch(`${apiOrigin}/api/tasks/${taskId}`, { method: "DELETE" });
    if (!response.ok) {
      setTaskStatus("delete failed");
      return;
    }
    setTasks((current) => {
      const nextTasks = current.filter((task) => task.id !== taskId);
      setSelectedTaskId((selected) => (selected === taskId ? nextTasks[0]?.id || null : selected));
      return nextTasks;
    });
    setTaskStatus("deleted");
  }

  async function loadChatSessions() {
    setSessionStatus("loading");
    try {
      const response = await fetch(`${apiOrigin}/api/chat/sessions`);
      if (!response.ok) {
        throw new Error(`session list failed: ${response.status}`);
      }
      const payload = await response.json();
      const nextSessions = Array.isArray(payload.sessions) ? payload.sessions : [];
      setChatSessions(nextSessions);
      if (!selectedSessionId && nextSessions[0]) {
        setSelectedSessionId(nextSessions[0].id);
        await loadSessionDetail(nextSessions[0].id);
      }
      setSessionStatus("loaded");
    } catch {
      setSessionStatus("interrupted");
    }
  }

  async function loadSessionDetail(sessionId, { resetState = true } = {}) {
    const response = await fetch(`${apiOrigin}/api/chat/sessions/${sessionId}`);
    const payload = await response.json();
    if (payload.error) {
      setSessionStatus("interrupted");
      return;
    }
    if (resetState) {
      resetRequestState();
      setPreviousResponseId(null);
    }
    setSelectedSessionId(sessionId);
    setMessages(
      (payload.messages || []).map((message) => ({
        id: message.id,
        role: message.role,
        content: message.content,
      })),
    );
  }

  async function createChatSession({ resetState = true, title = "New chat" } = {}) {
    const response = await fetch(`${apiOrigin}/api/chat/sessions`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ title }),
    });
    const session = await response.json();
    setChatSessions((current) => [session, ...current]);
    if (resetState) {
      resetRequestState();
    }
    setSelectedSessionId(session.id);
    setMessages([]);
    setPreviousResponseId(null);
    return session;
  }

  async function updateChatSession(sessionId, patch) {
    const response = await fetch(`${apiOrigin}/api/chat/sessions/${sessionId}`, {
      method: "PATCH",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(patch),
    });
    const session = await response.json();
    if (!session.error) {
      setChatSessions((current) =>
        current.map((item) => (item.id === session.id ? session : item)),
      );
    }
    return session;
  }

  async function deleteChatSessionForever(sessionId) {
    await fetch(`${apiOrigin}/api/chat/sessions/${sessionId}`, {
      method: "DELETE",
    });
    setChatSessions((current) => current.filter((item) => item.id !== sessionId));
    if (selectedSessionId === sessionId) {
      resetRequestState();
      setSelectedSessionId(null);
      setMessages(initialMessages);
      setPreviousResponseId(null);
    }
  }

  async function loadMemories() {
    setMemoryStatus("loading");
    try {
      const response = await fetch(`${apiOrigin}/api/memory`);
      const payload = await response.json();
      setMemories(Array.isArray(payload.memories) ? payload.memories : []);
      setMemoryStatus("loaded");
    } catch {
      setMemoryStatus("interrupted");
    }
  }

  async function createMemory(content = memoryDraft) {
    const cleanContent = content.trim();
    if (!cleanContent) {
      return;
    }
    const response = await fetch(`${apiOrigin}/api/memory`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ content: cleanContent }),
    });
    const memory = await response.json();
    if (!memory.error) {
      setMemories((current) => [memory, ...current]);
      setMemoryDraft("");
    }
  }

  async function handleSubmit(event) {
    event.preventDefault();
    const prompt = draft.trim();
    if (!prompt || isSending || submitInFlightRef.current) {
      return;
    }
    submitInFlightRef.current = true;
    let sessionId = selectedSessionId;
    try {
      const generatedTitle = titleFromPrompt(prompt);
      if (!sessionId) {
        const session = await createChatSession({
          resetState: false,
          title: generatedTitle,
        });
        sessionId = session.id;
      } else if (shouldAutoTitleSession(chatSessions, sessionId, messages)) {
        await updateChatSession(sessionId, { title: generatedTitle });
      }
      const userMessage = {
        id: `user-${Date.now()}`,
        role: "user",
        content: prompt,
      };
      const nextMessages = [...messages, userMessage];
      setMessages(nextMessages);
      setDraft("");
      setStreamStatus("waiting");
      setSendStatus("sending");
      const response = await fetch(`${apiOrigin}/api/chat/sessions/${sessionId}/stream`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          message: prompt,
          previous_response_id: previousResponseId,
        }),
      });
      if (!response.ok) {
        throw new Error(`chat stream failed: ${response.status}`);
      }
      setSendStatus("waiting");
      await readSsePayloads(response, (payload) => {
        const responseId = extractCompletedResponseId(payload);
        if (responseId) {
          setPreviousResponseId(responseId);
        }
        const assistantText = extractAssistantText(payload);
        if (assistantText) {
          setSendStatus("receiving");
          setMessages((current) =>
            appendAssistantDelta(current, assistantText),
          );
        }
      });
      setStreamStatus("complete");
      setSendStatus("complete");
      await loadSessionDetail(sessionId, { resetState: false });
      await loadChatSessions();
    } catch (error) {
      setStreamStatus("interrupted");
      setSendStatus("interrupted");
      setMessages((current) =>
        appendAssistantDelta(
          current,
          error instanceof Error ? error.message : "chat stream failed",
        ),
      );
    } finally {
      submitInFlightRef.current = false;
    }
  }

  if (view === "login") {
    return (
      <main className="min-h-screen bg-[radial-gradient(circle_at_top_left,rgba(16,185,129,0.18),transparent_32%),linear-gradient(135deg,#f8fafc,#eef7f2)] p-5 text-slate-950 sm:p-8">
        <section
          className="mx-auto grid min-h-[calc(100vh-40px)] max-w-6xl items-center"
          aria-label="Login Screen"
        >
          <div className="grid gap-8 lg:grid-cols-[minmax(0,0.95fr)_minmax(360px,0.7fr)] lg:items-center">
            <div className="max-w-3xl">
              <p className="text-xs font-extrabold uppercase text-emerald-700">
                DirectPass
              </p>
              <h1 className="mt-3 max-w-3xl text-4xl font-black leading-none tracking-normal text-slate-950 sm:text-6xl">
                Connect ChatGPT
              </h1>
              <p className="mt-5 max-w-2xl text-lg leading-8 text-slate-600">
                Bring your account online, then manage chat requests, skills,
                and activity from one composed operator workspace.
              </p>
              {authError ? (
                <p className="mt-5 max-w-2xl rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm font-semibold leading-6 text-rose-900">
                  Login failed: {authError}
                </p>
              ) : null}
              <div className="mt-8 flex flex-wrap gap-3">
                <button
                  className={primaryButton}
                  type="button"
                  onClick={beginPkceFlow}
                >
                  Connect ChatGPT Account
                </button>
                <button
                  className={secondaryButton}
                  type="button"
                  onClick={openApp}
                >
                  Open chatbox
                </button>
              </div>
            </div>

            <div className={`${panelClass} grid gap-5 p-5 sm:p-6`}>
              <StatusMetric label="Auth handoff" value="PKCE ready" />
              <StatusMetric label="Workspace" value="Chat, skills, activity" />
              <StatusMetric label="Stream target" value={apiOrigin} />
            </div>
          </div>
        </section>
      </main>
    );
  }

  return (
    <main
      className="grid min-h-screen bg-slate-100 text-slate-950 lg:h-screen lg:grid-cols-[280px_minmax(0,1fr)] lg:overflow-hidden"
      aria-label="DirectPass application shell"
    >
      <aside
        className="grid gap-6 bg-slate-950 p-4 text-white lg:min-h-0 lg:overflow-auto lg:grid-rows-[auto_1fr_auto] lg:p-5"
        aria-label="Main navigation"
      >
        <div className="flex items-center gap-3">
          <span className="grid h-11 w-11 place-items-center rounded-lg bg-emerald-200 text-sm font-black text-emerald-900">
            DP
          </span>
          <div>
            <p className="text-xs font-extrabold uppercase text-emerald-300">
              DirectPass
            </p>
            <strong className="mt-0.5 block text-lg">Operator</strong>
          </div>
        </div>

        <nav className="grid content-start gap-2 sm:grid-cols-3 lg:grid-cols-1">
          {navigationItems.map((item) => (
            <button
              className={`grid min-h-16 grid-cols-[36px_minmax(0,1fr)] items-center gap-3 rounded-lg px-3 text-left transition ${
                activePage === item.id
                  ? "bg-white text-slate-950 shadow-sm"
                  : "bg-transparent text-slate-300 hover:bg-white/10 hover:text-white"
              }`}
              type="button"
              onClick={() => setActivePage(item.id)}
              key={item.id}
            >
              <span
                className={`grid h-9 w-9 place-items-center rounded-lg text-sm font-black ${
                  activePage === item.id
                    ? "bg-emerald-100 text-emerald-800"
                    : "bg-white/10 text-emerald-200"
                }`}
              >
                {item.glyph}
              </span>
              <span className="min-w-0">
                <span className="block text-sm font-extrabold">
                  {item.label}
                </span>
                <small className="block truncate text-xs opacity-70">
                  {item.eyebrow}
                </small>
              </span>
            </button>
          ))}
        </nav>

        <div className="grid gap-3 border-t border-white/10 pt-4 sm:grid-cols-[1fr_auto] sm:items-center lg:grid-cols-1">
          <div>
            <span
              className={`inline-flex rounded-full px-2.5 py-1 text-xs font-extrabold uppercase ${statusPillClass(
                sendStatus,
              )}`}
            >
              {sendStatusDetails.shortLabel}
            </span>
            <p className="mt-2 text-sm leading-5 text-slate-300">
              {sendStatusDetails.label}
            </p>
          </div>
          <button
            className="inline-flex min-h-10 items-center justify-center rounded-lg border border-white/15 bg-white/10 px-4 text-sm font-extrabold text-white transition hover:bg-white/20"
            type="button"
            onClick={handleLogout}
          >
            Logout
          </button>
        </div>
      </aside>

      <section className="grid min-w-0 grid-rows-[auto_minmax(0,1fr)] gap-4 p-4 sm:p-5 lg:min-h-0 lg:overflow-hidden lg:p-6">
        <header className={`${panelClass} flex min-h-28 items-center p-5`}>
          <div>
            <p className="text-xs font-extrabold uppercase text-emerald-700">
              {pageDetails.eyebrow}
            </p>
            <h1 className="mt-1 text-3xl font-black leading-none tracking-normal text-slate-950 sm:text-5xl">
              {pageDetails.label}
            </h1>
          </div>
        </header>

        {activePage === "chat" ? (
          <ChatPage
            chatSessions={chatSessions}
            draft={draft}
            isSending={isSending}
            messages={messages}
            onCreateSession={createChatSession}
            onDeleteSessionForever={deleteChatSessionForever}
            onDraftChange={setDraft}
            onSaveMemory={createMemory}
            onSelectSession={loadSessionDetail}
            onSubmit={handleSubmit}
            onUpdateSession={updateChatSession}
            selectedSessionId={selectedSessionId}
            sendStatus={sendStatus}
            sendStatusDetails={sendStatusDetails}
            sessionStatus={sessionStatus}
          />
        ) : null}
        {activePage === "tasks" ? (
          <TaskDashboardPage
            mode={taskMode}
            onCancelTask={handleCancelTask}
            onDeleteTask={handleDeleteTask}
            onModeChange={setTaskMode}
            onSkillChange={setTaskSkillId}
            onViewTaskArtifact={handleViewTaskArtifact}
            onPromptChange={setTaskPrompt}
            onSelectTask={setSelectedTaskId}
            onSubmit={handleTaskSubmit}
            prompt={taskPrompt}
            selectedTaskId={selectedTaskId}
            skillId={taskSkillId}
            status={taskStatus}
            tasks={tasks}
          />
        ) : null}
        {activePage === "memory" ? (
          <MemoryPage
            memories={memories}
            memoryDraft={memoryDraft}
            memoryStatus={memoryStatus}
            onCreateMemory={createMemory}
            onMemoryDraftChange={setMemoryDraft}
          />
        ) : null}
        {activePage === "skills" ? <SkillsPage /> : null}
        {activePage === "activity" ? (
          <ActivityPage
            sendStatusDetails={sendStatusDetails}
            streamStatus={streamStatus}
          />
        ) : null}
      </section>
    </main>
  );
}

function initialView() {
  const params = new URLSearchParams(window.location.search);
  return params.get("view") === "chat" || params.get("connected") === "1"
    ? "app"
    : "login";
}

function initialAuthError() {
  const params = new URLSearchParams(window.location.search);
  return params.get("auth_error");
}

const sendStatusCopy = {
  idle: {
    shortLabel: "ready",
    label: "Ready to send",
    description: "Your next message will be sent to the DirectPass backend.",
    placeholder: "",
  },
  sending: {
    shortLabel: "sending",
    label: "Sending request",
    description:
      "DirectPass is packaging your message and posting it to the chat stream endpoint.",
    placeholder: "Sending your message to the backend...",
  },
  waiting: {
    shortLabel: "waiting",
    label: "Waiting for the model",
    description:
      "The backend accepted the request and is waiting for assistant output.",
    placeholder: "Waiting for the assistant to start responding...",
  },
  receiving: {
    shortLabel: "receiving",
    label: "Receiving response",
    description:
      "Assistant output is being read from the stream and added to the transcript.",
    placeholder: "Receiving the assistant response...",
  },
  complete: {
    shortLabel: "done",
    label: "Response complete",
    description:
      "The last message finished successfully. You can send another message.",
    placeholder: "",
  },
  interrupted: {
    shortLabel: "needs attention",
    label: "Request interrupted",
    description:
      "The last send did not complete. Review the assistant message for the error details.",
    placeholder: "",
  },
};

function statusPillClass(sendStatus) {
  if (sendStatus === "interrupted") {
    return "bg-rose-100 text-rose-800";
  }
  if (sendStatus === "complete") {
    return "bg-emerald-100 text-emerald-800";
  }
  if (["sending", "waiting", "receiving"].includes(sendStatus)) {
    return "bg-amber-100 text-amber-800";
  }
  return "bg-slate-100 text-slate-700";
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

async function readSsePayloads(response, onPayload) {
  if (!response.body) {
    for (const payload of parseSsePayloads(await response.text())) {
      onPayload(payload);
    }
    return;
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
    buffer = buffer.replace(/\r\n/g, "\n");
    const events = buffer.split(/\n\n+/);
    buffer = done ? "" : events.pop() || "";
    for (const payload of parseSsePayloads(events.join("\n\n"))) {
      onPayload(payload);
    }
    if (done) {
      break;
    }
  }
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
  if (
    payload.event !== "response.completed" &&
    payload.type !== "response.completed"
  ) {
    return "";
  }
  const response = payload.response;
  if (response && typeof response.id === "string") {
    return response.id;
  }
  return typeof payload.id === "string" ? payload.id : "";
}

function shouldAutoTitleSession(sessions, sessionId, messages) {
  const session = sessions.find((item) => item.id === sessionId);
  return (
    session?.title === "New chat" &&
    !messages.some((message) => message.role === "user")
  );
}

function titleFromPrompt(prompt) {
  return (
    prompt
      .replace(/[`*_#>\[\]()]/g, "")
      .replace(/\s+/g, " ")
      .trim()
      .split(" ")
      .slice(0, 8)
      .join(" ") || "New chat"
  ).slice(0, 64);
}

createRoot(document.getElementById("root")).render(<App />);

export default App;
