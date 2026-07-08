import React, { useEffect, useMemo, useRef, useState } from "react";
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

const navigationItems = [
  { id: "chat", label: "Chat", eyebrow: "Live request", glyph: "C" },
  { id: "tasks", label: "Tasks", eyebrow: "Durable runs", glyph: "T" },
  { id: "memory", label: "Memory", eyebrow: "Pinned context", glyph: "M" },
  { id: "skills", label: "Skills", eyebrow: "Tool library", glyph: "S" },
  { id: "activity", label: "Activity", eyebrow: "Run status", glyph: "A" },
];

const skillCards = [
  {
    title: "Browser auth",
    status: "Ready",
    description:
      "Connects DirectPass to the ChatGPT account flow and keeps login handoff visible.",
  },
  {
    title: "Streaming chat",
    status: "Live",
    description:
      "Posts messages to the backend, reads assistant output, and updates the transcript.",
  },
  {
    title: "Progress tracking",
    status: "Active",
    description:
      "Shows every send step so long-running requests do not feel stuck.",
  },
];

const activityItems = [
  "Connection status updates from the chat stream.",
  "Request progress moves through send, wait, receive, and complete.",
  "Interrupted sends are surfaced in the transcript for quick diagnosis.",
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

  const latestAssistantText = useMemo(
    () =>
      messages
        .filter((message) => message.role === "assistant")
        .map((message) => message.content)
        .join("\n\n"),
    [messages],
  );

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
    setTaskStatus("idle");
    setChatSessions([]);
    setSelectedSessionId(null);
    setSessionStatus("idle");
    setMemories([]);
    setMemoryDraft("");
    setMemoryStatus("idle");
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
        mode: taskMode,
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

  async function loadSessionDetail(sessionId) {
    const response = await fetch(`${apiOrigin}/api/chat/sessions/${sessionId}`);
    const payload = await response.json();
    if (payload.error) {
      setSessionStatus("interrupted");
      return;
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

  async function createChatSession() {
    const response = await fetch(`${apiOrigin}/api/chat/sessions`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ title: "New chat" }),
    });
    const session = await response.json();
    setChatSessions((current) => [session, ...current]);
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
      if (!sessionId) {
        const session = await createChatSession();
        sessionId = session.id;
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
      const text = await response.text();
      setSendStatus("receiving");
      for (const payload of parseSsePayloads(text)) {
        const responseId = extractCompletedResponseId(payload);
        if (responseId) {
          setPreviousResponseId(responseId);
        }
        const assistantText = extractAssistantText(payload);
        if (assistantText) {
          setMessages((current) =>
            appendAssistantDelta(current, assistantText),
          );
        }
      }
      setStreamStatus("complete");
      setSendStatus("complete");
      await loadSessionDetail(sessionId);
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
            latestAssistantText={latestAssistantText}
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
            onModeChange={setTaskMode}
            onPromptChange={setTaskPrompt}
            onSelectTask={setSelectedTaskId}
            onSubmit={handleTaskSubmit}
            prompt={taskPrompt}
            selectedTaskId={selectedTaskId}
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

function TaskDashboardPage({
  mode,
  onCancelTask,
  onModeChange,
  onPromptChange,
  onSelectTask,
  onSubmit,
  prompt,
  selectedTaskId,
  status,
  tasks,
}) {
  const selectedTask =
    tasks.find((task) => task.id === selectedTaskId) || tasks[0] || null;

  return (
    <section
      className="grid min-h-0 gap-4 xl:h-full xl:grid-cols-[minmax(320px,420px)_minmax(0,1fr)]"
      aria-label="Task dashboard"
    >
      <section className={`${panelClass} grid content-start gap-4 p-4`}>
        <PanelHeading title="New durable task" meta={status} />
        <form className="grid gap-3" onSubmit={onSubmit}>
          <div className="grid grid-cols-2 gap-2" aria-label="Task mode selector">
            {["research", "code"].map((item) => (
              <button
                className={`min-h-11 rounded-lg border px-3 text-sm font-extrabold capitalize ${
                  mode === item
                    ? "border-emerald-700 bg-emerald-50 text-emerald-900"
                    : "border-slate-200 bg-white text-slate-700"
                }`}
                type="button"
                onClick={() => onModeChange(item)}
                key={item}
              >
                {item}
              </button>
            ))}
          </div>
          <textarea
            className="min-h-32 w-full resize-y rounded-lg border border-slate-300 px-3 py-3 outline-none transition focus:border-emerald-600 focus:ring-2 focus:ring-emerald-100"
            aria-label="Task prompt"
            value={prompt}
            onChange={(event) => onPromptChange(event.target.value)}
            placeholder="Describe a long-running research or code-generation task..."
          />
          <button className={primaryButton} type="submit">
            Start task
          </button>
        </form>

        <div className="grid gap-2" aria-label="Task list">
          {tasks.length ? (
            tasks.map((task) => (
              <button
                className={`grid gap-1 rounded-lg border p-3 text-left ${
                  selectedTask?.id === task.id
                    ? "border-emerald-700 bg-emerald-50"
                    : "border-slate-200 bg-white"
                }`}
                type="button"
                onClick={() => onSelectTask(task.id)}
                key={task.id}
              >
                <span className="text-xs font-extrabold uppercase text-slate-500">
                  {task.mode} / {task.status}
                </span>
                <strong className="line-clamp-2 text-sm text-slate-950">
                  {task.prompt}
                </strong>
              </button>
            ))
          ) : (
            <p className="rounded-lg border border-dashed border-slate-300 p-4 text-sm text-slate-600">
              Durable task history will appear here.
            </p>
          )}
        </div>
      </section>

      <TaskDetail task={selectedTask} onCancelTask={onCancelTask} />
    </section>
  );
}

function TaskDetail({ task, onCancelTask }) {
  if (!task) {
    return (
      <section className={`${panelClass} grid place-items-center p-6`}>
        <p className="text-slate-600">Select or start a durable task.</p>
      </section>
    );
  }

  const canCancel = ["queued", "running", "waiting_for_approval"].includes(
    task.status,
  );

  return (
    <section
      className={`${panelClass} grid min-h-0 grid-rows-[auto_auto_minmax(0,1fr)] gap-4 overflow-hidden p-4`}
      aria-label="Task detail"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <span className="text-xs font-extrabold uppercase text-emerald-700">
            {task.mode} task
          </span>
          <h2 className="mt-1 text-2xl font-black text-slate-950">
            {task.status}
          </h2>
        </div>
        <button
          className={secondaryButton}
          type="button"
          disabled={!canCancel}
          onClick={() => onCancelTask(task.id)}
        >
          Cancel task
        </button>
      </div>

      <p className="rounded-lg bg-slate-50 p-3 leading-6 text-slate-700">
        {task.prompt}
      </p>

      <div className="grid min-h-0 gap-4 overflow-y-auto overscroll-contain pr-1 lg:grid-cols-2">
        <section className="grid content-start gap-3" aria-label="Task events">
          <PanelHeading
            title="Event timeline"
            meta={`${task.events?.length || 0} events`}
          />
          {(task.events || []).map((event) => (
            <article
              className="rounded-lg border border-slate-200 bg-white p-3"
              key={event.id}
            >
              <span className="text-xs font-extrabold uppercase text-slate-500">
                {event.type}
              </span>
              <p className="mt-1 whitespace-pre-wrap text-sm leading-6 text-slate-700">
                {event.message}
              </p>
            </article>
          ))}
        </section>

        <section className="grid min-h-0 grid-rows-[auto_minmax(0,1fr)] gap-3">
          <PanelHeading title="Final answer" meta={task.error ? "error" : "result"} />
          <pre className="min-h-0 whitespace-pre-wrap rounded-lg bg-slate-950 p-4 text-sm leading-6 text-slate-50">
            {task.error || task.final_answer || "Waiting for task output..."}
          </pre>
        </section>
      </div>
    </section>
  );
}

function ChatPage({
  chatSessions,
  draft,
  isSending,
  latestAssistantText,
  messages,
  onCreateSession,
  onDeleteSessionForever,
  onDraftChange,
  onSaveMemory,
  onSelectSession,
  onSubmit,
  onUpdateSession,
  selectedSessionId,
  sendStatus,
  sendStatusDetails,
  sessionStatus,
}) {
  const selectedSession = chatSessions.find((item) => item.id === selectedSessionId);
  const memoryEnabled = selectedSession?.memory_enabled ?? true;

  return (
    <section
      className="grid min-h-0 gap-4 lg:h-full xl:grid-cols-[260px_minmax(0,1fr)_minmax(300px,380px)] xl:grid-rows-[auto_minmax(0,1fr)_auto]"
      aria-label="Chatbox View"
    >
      <aside
        className={`${panelClass} grid content-start gap-3 overflow-hidden p-4 xl:row-span-3`}
        aria-label="Chat sessions"
      >
        <PanelHeading title="Sessions" meta={sessionStatus} />
        <button className={secondaryButton} type="button" onClick={onCreateSession}>
          New chat
        </button>
        <div className="grid max-h-[48vh] gap-2 overflow-y-auto overscroll-contain pr-1 xl:max-h-none">
          {chatSessions.length ? (
            chatSessions.map((session) => (
              <button
                className={`grid gap-1 rounded-lg border p-3 text-left ${
                  selectedSessionId === session.id
                    ? "border-emerald-700 bg-emerald-50"
                    : "border-slate-200 bg-white"
                }`}
                type="button"
                onClick={() => onSelectSession(session.id)}
                key={session.id}
              >
                <strong className="truncate text-sm text-slate-950">
                  {session.title}
                </strong>
                <span className="text-xs font-extrabold uppercase text-slate-500">
                  memory {session.memory_enabled ? "on" : "off"}
                </span>
              </button>
            ))
          ) : (
            <p className="rounded-lg border border-dashed border-slate-300 p-3 text-sm text-slate-600">
              Start a new chat session.
            </p>
          )}
        </div>
        {selectedSessionId ? (
          <div className="grid gap-2">
            <button
              className={secondaryButton}
              type="button"
              onClick={() =>
                onUpdateSession(selectedSessionId, {
                  memory_enabled: !memoryEnabled,
                })
              }
            >
              memoryEnabled {memoryEnabled ? "on" : "off"}
            </button>
            <button
              className={secondaryButton}
              type="button"
              onClick={() => onUpdateSession(selectedSessionId, { status: "archived" })}
            >
              Archive
            </button>
            <button
              className={secondaryButton}
              type="button"
              onClick={() => onDeleteSessionForever(selectedSessionId)}
            >
              Delete forever
            </button>
          </div>
        ) : null}
      </aside>

      <section
        className={`${panelClass} grid gap-4 p-4 lg:grid-cols-[minmax(0,1fr)_minmax(420px,0.95fr)] lg:items-center xl:col-span-2`}
        aria-label="Message send progress"
      >
        <div>
          <span className="block font-extrabold text-slate-900">
            {sendStatusDetails.label}
          </span>
          <p className="mt-1 text-sm leading-6 text-slate-600">
            {sendStatusDetails.description}
          </p>
        </div>
        <ol className="grid list-none gap-2 p-0 sm:grid-cols-4">
          {requestSteps.map((step) => (
            <li
              className={`grid min-h-11 place-items-center rounded-lg border px-3 py-2 text-center text-xs font-extrabold uppercase ${stepStatusClass(
                step.id,
                sendStatus,
              )}`}
              key={step.id}
            >
              {step.label}
            </li>
          ))}
        </ol>
      </section>

      <section
        className={`${panelClass} grid min-h-0 grid-rows-[auto_minmax(0,1fr)] gap-3 overflow-hidden p-4`}
        aria-label="Streaming text panel"
      >
        <PanelHeading
          title="Conversation"
          meta={`${messages.length} messages`}
        />
        <div className="grid min-h-0 max-h-[46vh] content-start gap-3 overflow-y-auto overscroll-contain pr-1 lg:max-h-none">
          {messages.map((message) => (
            <article
              className={`grid max-w-[min(82%,680px)] gap-1.5 rounded-lg px-3.5 py-3 leading-6 ${
                message.role === "user"
                  ? "justify-self-end bg-amber-100 text-slate-950"
                  : "justify-self-start bg-emerald-50 text-slate-900"
              }`}
              key={message.id}
            >
              <span className="text-xs font-extrabold uppercase text-slate-500">
                {message.role}
              </span>
              <p className="whitespace-pre-wrap">{message.content}</p>
              <button
                className="justify-self-start text-xs font-extrabold uppercase text-emerald-800"
                type="button"
                onClick={() => onSaveMemory(message.content)}
              >
                Save to memory
              </button>
            </article>
          ))}
          {isSending ? (
            <article
              className="grid max-w-[min(82%,680px)] justify-self-start gap-1.5 rounded-lg border border-dashed border-emerald-300 bg-emerald-50 px-3.5 py-3 leading-6 text-emerald-950"
              aria-live="polite"
            >
              <span className="text-xs font-extrabold uppercase text-emerald-700">
                assistant
              </span>
              <p>{sendStatusDetails.placeholder}</p>
            </article>
          ) : null}
        </div>
      </section>

      <aside
        className={`${panelClass} grid min-h-0 grid-rows-[auto_minmax(0,1fr)] gap-3 overflow-hidden p-4 xl:row-span-2`}
        aria-label="Live assistant response"
      >
        <PanelHeading title="Assistant stream" meta="Live text" />
        <pre className="min-h-0 max-h-[38vh] overflow-y-auto overscroll-contain whitespace-pre-wrap rounded-lg bg-slate-950 p-4 text-sm leading-6 text-slate-50 lg:max-h-none">
          {latestAssistantText ||
            "Assistant output will appear here as it streams."}
        </pre>
      </aside>

      <form
        className={`${panelClass} grid items-end gap-3 p-4 sm:grid-cols-[minmax(0,1fr)_116px]`}
        onSubmit={onSubmit}
      >
        <label
          className="text-xs font-extrabold uppercase text-slate-600 sm:col-span-2"
          htmlFor="chat-input"
        >
          Message
        </label>
        <textarea
          className="min-h-24 w-full resize-y rounded-lg border border-slate-300 px-3 py-3 outline-none transition focus:border-emerald-600 focus:ring-2 focus:ring-emerald-100"
          id="chat-input"
          rows="3"
          value={draft}
          onChange={(event) => onDraftChange(event.target.value)}
          disabled={isSending}
          placeholder="Ask DirectPass to run a request..."
        />
        <button className={primaryButton} type="submit" disabled={isSending}>
          {isSending ? "Sending..." : "Send"}
        </button>
      </form>
    </section>
  );
}

function SkillsPage() {
  return (
    <section
      className="grid content-start gap-4 md:grid-cols-3"
      aria-label="Skills page"
    >
      {skillCards.map((skill) => (
        <article
          className={`${panelClass} grid min-h-44 gap-4 p-5`}
          key={skill.title}
        >
          <PanelHeading title={skill.title} meta={skill.status} />
          <p className="leading-7 text-slate-600">{skill.description}</p>
        </article>
      ))}
    </section>
  );
}

function MemoryPage({
  memories,
  memoryDraft,
  memoryStatus,
  onCreateMemory,
  onMemoryDraftChange,
}) {
  return (
    <section className="grid content-start gap-4" aria-label="Memory page">
      <section className={`${panelClass} grid gap-3 p-4`}>
        <PanelHeading title="Pinned memories" meta={memoryStatus} />
        <form
          className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_132px]"
          onSubmit={(event) => {
            event.preventDefault();
            onCreateMemory();
          }}
        >
          <textarea
            className="min-h-20 rounded-lg border border-slate-300 px-3 py-3 outline-none transition focus:border-emerald-600 focus:ring-2 focus:ring-emerald-100"
            value={memoryDraft}
            onChange={(event) => onMemoryDraftChange(event.target.value)}
            placeholder="Add a pinned memory..."
          />
          <button className={primaryButton} type="submit">
            Add memory
          </button>
        </form>
        <div className="grid gap-2">
          {memories.length ? (
            memories.map((memory) => (
              <article
                className="rounded-lg border border-slate-200 bg-white p-3"
                key={memory.id}
              >
                <span className="text-xs font-extrabold uppercase text-slate-500">
                  {memory.status}
                </span>
                <p className="mt-1 leading-6 text-slate-700">{memory.content}</p>
              </article>
            ))
          ) : (
            <p className="rounded-lg border border-dashed border-slate-300 p-4 text-sm text-slate-600">
              Pinned memories will appear here.
            </p>
          )}
        </div>
      </section>
    </section>
  );
}

function ActivityPage({ sendStatusDetails, streamStatus }) {
  return (
    <section
      className={`${panelClass} grid content-start gap-5 p-5`}
      aria-label="Activity page"
    >
      <div className="grid gap-3 md:grid-cols-2">
        <StatusMetric label="Connection" value={streamStatus} />
        <StatusMetric label="Request" value={sendStatusDetails.label} />
      </div>
      <ul className="grid gap-3 pl-5 leading-7 text-slate-600">
        {activityItems.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </section>
  );
}

function PanelHeading({ title, meta }) {
  return (
    <div className="flex items-center justify-between gap-3">
      <h2 className="text-base font-black text-slate-950">{title}</h2>
      <span className="text-xs font-extrabold uppercase text-slate-500">
        {meta}
      </span>
    </div>
  );
}

function StatusMetric({ label, value }) {
  return (
    <article className="grid gap-2 rounded-lg border border-slate-200 bg-slate-50 p-4">
      <span className="text-xs font-extrabold uppercase text-slate-500">
        {label}
      </span>
      <strong className="break-words text-slate-950">{value}</strong>
    </article>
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

const requestSteps = [
  { id: "sending", label: "Send request" },
  { id: "waiting", label: "Wait for response" },
  { id: "receiving", label: "Receive stream" },
  { id: "complete", label: "Complete" },
];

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

const stepOrder = requestSteps.map((step) => step.id);

function stepStatusClass(stepId, sendStatus) {
  const currentIndex = stepOrder.indexOf(sendStatus);
  const stepIndex = stepOrder.indexOf(stepId);
  if (sendStatus === "interrupted") {
    return stepIndex <= 1
      ? "border-rose-200 bg-rose-50 text-rose-800"
      : "border-slate-200 bg-slate-50 text-slate-500";
  }
  if (currentIndex === -1) {
    return "border-slate-200 bg-slate-50 text-slate-500";
  }
  if (stepIndex < currentIndex) {
    return "border-emerald-200 bg-emerald-50 text-emerald-800";
  }
  if (stepIndex === currentIndex) {
    return "border-amber-200 bg-amber-50 text-amber-800";
  }
  return "border-slate-200 bg-slate-50 text-slate-500";
}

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

createRoot(document.getElementById("root")).render(<App />);

export default App;
