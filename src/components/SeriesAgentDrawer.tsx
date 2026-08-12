import { Bot, LoaderCircle, MessageSquarePlus, PanelRightClose, Send, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import {
  cancelAgentChatMessage,
  createAgentChatSession,
  listAgentChatSessions,
  loadAgentChatSession,
  sendAgentChatMessage,
  type AgentChatContext,
  type AgentChatSession,
} from "../lib/agentRuntimeApi";

export function SeriesAgentDrawer({ projectId, open, context, onClose }: {
  projectId: string;
  open: boolean;
  context: AgentChatContext;
  onClose: () => void;
}) {
  const [session, setSession] = useState<AgentChatSession | null>(null);
  const [draft, setDraft] = useState("");
  const [width, setWidth] = useState(360);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    let disposed = false;
    setBusy(true);
    void listAgentChatSessions(projectId).then(async ({ sessions }) => {
      const chatStage = normalizedStage(context.stage);
      const current = sessions.find((item) => item.stage === chatStage) ?? await createAgentChatSession(projectId, chatStage, `${context.stageLabel}讨论`);
      if (!disposed) setSession(current);
    }).catch((loadError) => {
      if (!disposed) setError(messageOf(loadError, "聊天会话读取失败"));
    }).finally(() => { if (!disposed) setBusy(false); });
    return () => { disposed = true; };
  }, [open, projectId, context.stage]);

  useEffect(() => {
    if (!open || !session || !["queued", "running"].includes(session.status)) return;
    const timer = window.setInterval(() => {
      void loadAgentChatSession(projectId, session.sessionId).then((next) => setSession(next)).catch(() => undefined);
    }, 1400);
    return () => window.clearInterval(timer);
  }, [open, projectId, session?.sessionId, session?.status]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [session?.messages.length, session?.status]);

  async function newSession() {
    setBusy(true);
    setError("");
    try {
      setSession(await createAgentChatSession(projectId, normalizedStage(context.stage), `${context.stageLabel}讨论`));
    } catch (createError) {
      setError(messageOf(createError, "新建对话失败"));
    } finally { setBusy(false); }
  }

  async function send() {
    const content = draft.trim();
    if (!session || !content || ["queued", "running"].includes(session.status)) return;
    setBusy(true);
    setError("");
    try {
      setSession(await sendAgentChatMessage(projectId, session.sessionId, content, context));
      setDraft("");
    } catch (sendError) {
      setError(messageOf(sendError, "消息发送失败"));
    } finally { setBusy(false); }
  }

  async function cancel() {
    if (!session) return;
    setBusy(true);
    try { setSession(await cancelAgentChatMessage(projectId, session.sessionId)); }
    catch (cancelError) { setError(messageOf(cancelError, "停止回答失败")); }
    finally { setBusy(false); }
  }

  function startResize(event: React.MouseEvent) {
    event.preventDefault();
    const startX = event.clientX;
    const startWidth = width;
    const move = (next: MouseEvent) => setWidth(Math.min(560, Math.max(320, startWidth + startX - next.clientX)));
    const stop = () => { window.removeEventListener("mousemove", move); window.removeEventListener("mouseup", stop); };
    window.addEventListener("mousemove", move);
    window.addEventListener("mouseup", stop);
  }

  if (!open) return null;
  const running = session && ["queued", "running"].includes(session.status);
  const contextItems = [context.stageLabel, context.assetName, context.versionName, context.sceneId].filter(Boolean);
  return <aside className="series-agent-drawer" style={{ width }} aria-label="全集 Agent 对话">
    <button className="series-agent-resizer" aria-label="调整聊天栏宽度" onMouseDown={startResize} />
    <header className="series-agent-drawer-head">
      <div><span><Bot size={17} /></span><div><strong>全集 Agent</strong><small>讨论与建议模式</small></div></div>
      <div><button title="新建对话" onClick={() => void newSession()} disabled={busy || Boolean(running)}><MessageSquarePlus size={16} /></button><button title="关闭对话" onClick={onClose}><PanelRightClose size={17} /></button></div>
    </header>
    <div className="series-agent-context">{contextItems.map((item) => <span key={item}>{item}</span>)}</div>
    <div className="series-agent-chat-messages" ref={scrollRef}>
      {busy && !session && <div className="series-agent-chat-empty"><LoaderCircle className="spin" size={22} /><span>正在打开项目对话</span></div>}
      {session && !session.messages.length && <div className="series-agent-chat-empty"><Bot size={25} /><strong>可以开始讨论</strong><span>我会读取当前项目的剧本和正式全集产物，不会直接修改正式数据。</span></div>}
      {session?.messages.map((message) => <article key={message.messageId} className={`series-agent-message ${message.role}`}><span>{message.role === "user" ? "你" : "Agent"}</span><div>{message.content}</div></article>)}
      {running && <article className="series-agent-message assistant pending"><span>Agent</span><div><LoaderCircle className="spin" size={15} />正在读取项目资料并回答...</div></article>}
    </div>
    {(error || session?.error) && <div className="series-agent-chat-error">{error || session?.error}</div>}
    <footer className="series-agent-composer">
      <textarea value={draft} onChange={(event) => setDraft(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); void send(); } }} placeholder="询问当前阶段、资产或场记问题" />
      <div><small>Enter 发送 · 默认不修改正式数据</small>{running ? <button className="danger-button" onClick={() => void cancel()} disabled={busy}><Square size={14} />停止</button> : <button className="primary-button" onClick={() => void send()} disabled={busy || !draft.trim()}><Send size={15} />发送</button>}</div>
    </footer>
  </aside>;
}

function messageOf(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}

function normalizedStage(stage: string) {
  return ["series-screenplay", "series-direction", "series-art", "series-assets", "series-continuity"].includes(stage) ? stage : "series-screenplay";
}
