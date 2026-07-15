const shellButton =
  "inline-flex min-h-11 items-center justify-center rounded-lg px-4 text-sm font-extrabold transition focus:outline-none focus:ring-2 focus:ring-emerald-700 focus:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-70";
const primaryButton = `${shellButton} bg-emerald-800 text-white shadow-sm shadow-emerald-950/20 hover:bg-emerald-900`;
const secondaryButton = `${shellButton} border border-slate-200 bg-white text-slate-800 hover:border-emerald-200 hover:bg-emerald-50`;
const panelClass =
  "rounded-lg border border-slate-200 bg-white shadow-sm shadow-slate-900/5";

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

const requestSteps = [
  { id: "sending", label: "Sending request" },
  { id: "waiting", label: "Waiting for the model" },
  { id: "receiving", label: "Receiving response" },
  { id: "complete", label: "Response complete" },
];

export function TaskDashboardPage({
  mode,
  onCancelTask,
  onDeleteTask,
  onModeChange,
  onSkillChange,
  onViewTaskArtifact,
  onPromptChange,
  onSelectTask,
  onSubmit,
  prompt,
  selectedTaskId,
  skillId,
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
          <label className="grid gap-1 text-xs font-extrabold uppercase text-slate-600" htmlFor="task-skill">
            Skill
            <select
              className="min-h-11 rounded-lg border border-slate-300 bg-white px-3 text-sm normal-case text-slate-900"
              id="task-skill"
              value={skillId}
              onChange={(event) => {
                onSkillChange(event.target.value);
                if (event.target.value) onModeChange("research");
              }}
            >
              <option value="">General durable task</option>
              <option value="poc-strategy-planner">POC Strategy Planner</option>
              <option value="poc-deck-outline">POC Deck Outline</option>
            </select>
          </label>
          <div className="grid grid-cols-2 gap-2" aria-label="Task mode selector">
            {["research", "code"].map((item) => (
              <button
                className={`min-h-11 rounded-lg border px-3 text-sm font-extrabold capitalize ${
                  mode === item
                    ? "border-emerald-700 bg-emerald-50 text-emerald-900"
                    : "border-slate-200 bg-white text-slate-700"
                }`}
                type="button"
                disabled={Boolean(skillId)}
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
            placeholder={
              skillId === "poc-deck-outline"
                ? "Paste the reviewed POC Strategy Report..."
                : skillId
                  ? "Paste client notes, requirements, meeting summaries, or rough ideas..."
                  : "Describe a long-running research or code-generation task..."
            }
          />
          <button className={primaryButton} type="submit">
            {skillId ? "Run selected skill" : "Start task"}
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

      <TaskDetail
        task={selectedTask}
        onCancelTask={onCancelTask}
        onDeleteTask={onDeleteTask}
        onViewTaskArtifact={onViewTaskArtifact}
      />
    </section>
  );
}

function TaskDetail({ task, onCancelTask, onDeleteTask, onViewTaskArtifact }) {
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
  const canDelete = ["completed", "failed", "cancelled"].includes(task.status);
  const artifactName =
    {
      "poc-strategy-planner": "poc-strategy-report.md",
      "poc-deck-outline": "deck-outline.md",
    }[task.context?.skill_id] || "result.md";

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
        <div className="flex flex-wrap gap-2">
          <button
            className={secondaryButton}
            type="button"
            disabled={!canCancel}
            onClick={() => onCancelTask(task.id)}
          >
            Cancel task
          </button>
          {task.status === "completed" ? (
            <button
              className={secondaryButton}
              type="button"
              onClick={() => onViewTaskArtifact(task.id)}
            >
              View {artifactName}
            </button>
          ) : null}
          {canDelete ? (
            <button
              className={secondaryButton}
              type="button"
              onClick={() => onDeleteTask(task.id)}
            >
              Delete task
            </button>
          ) : null}
        </div>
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

export function ChatPage({
  chatSessions,
  draft,
  isSending,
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
      className="grid min-h-0 gap-4 lg:h-full xl:grid-cols-[260px_minmax(0,1fr)] xl:grid-rows-[auto_minmax(0,1fr)_auto]"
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
        className={`${panelClass} grid gap-4 p-4 lg:grid-cols-[minmax(0,1fr)_minmax(420px,0.95fr)] lg:items-center`}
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
              <MarkdownText text={message.content} />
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

export function SkillsPage() {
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

export function MemoryPage({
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

export function ActivityPage({ sendStatusDetails, streamStatus }) {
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

export function PanelHeading({ title, meta }) {
  return (
    <div className="flex items-center justify-between gap-3">
      <h2 className="text-base font-black text-slate-950">{title}</h2>
      <span className="text-xs font-extrabold uppercase text-slate-500">
        {meta}
      </span>
    </div>
  );
}

export function StatusMetric({ label, value }) {
  return (
    <article className="grid gap-2 rounded-lg border border-slate-200 bg-slate-50 p-4">
      <span className="text-xs font-extrabold uppercase text-slate-500">
        {label}
      </span>
      <strong className="break-words text-slate-950">{value}</strong>
    </article>
  );
}

function MarkdownText({ text, dark = false }) {
  const lines = text.split(/\r?\n/);
  const blocks = [];

  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index];
    const heading = line.match(/^(#{1,6})\s+(.+)$/);
    if (heading) {
      const Tag = `h${Math.min(heading[1].length, 3)}`;
      blocks.push(
        <Tag className={headingClass(heading[1].length, dark)} key={index}>
          {parseInline(heading[2])}
        </Tag>,
      );
      continue;
    }
    if (/^\s*-{3,}\s*$/.test(line)) {
      blocks.push(<hr className={dark ? "border-slate-700" : "border-slate-200"} key={index} />);
      continue;
    }
    const bullet = line.match(/^\s*[-*]\s+(.+)$/);
    if (bullet) {
      blocks.push(
        <ul className="list-disc pl-5" key={index}>
          <li>{parseInline(bullet[1])}</li>
        </ul>,
      );
      continue;
    }
    blocks.push(line ? <p key={index}>{parseInline(line)}</p> : <br key={index} />);
  }

  return <div className="grid gap-2 whitespace-pre-wrap break-words">{blocks}</div>;
}

function headingClass(level, dark) {
  const color = dark ? "text-white" : "text-slate-950";
  if (level === 1) return `text-xl font-black leading-7 ${color}`;
  if (level === 2) return `text-lg font-black leading-7 ${color}`;
  return `text-base font-extrabold leading-6 ${color}`;
}

function parseInline(text) {
  return text.split(/(`[^`]+`|\*\*[^*]+\*\*|\*[^*\n]+\*)/g).map((part, index) => {
    if (part.startsWith("`") && part.endsWith("`")) {
      return <code className="rounded bg-black/10 px-1 font-mono text-[0.95em]" key={index}>{part.slice(1, -1)}</code>;
    }
    if (part.startsWith("**") && part.endsWith("**")) {
      return <strong key={index}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("*") && part.endsWith("*")) {
      return <em key={index}>{part.slice(1, -1)}</em>;
    }
    return part;
  });
}

function stepStatusClass(stepId, sendStatus) {
  const order = ["sending", "waiting", "receiving", "complete"];
  const currentIndex = order.indexOf(sendStatus);
  const stepIndex = order.indexOf(stepId);
  if (sendStatus === "interrupted") {
    return "border-rose-200 bg-rose-50 text-rose-800";
  }
  if (stepIndex <= currentIndex) {
    return "border-emerald-700 bg-emerald-800 text-white";
  }
  return "border-slate-200 bg-white text-slate-500";
}
