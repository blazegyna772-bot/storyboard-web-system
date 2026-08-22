import { BookOpen, Bot, LoaderCircle, MessageSquarePlus, PanelRightClose, Send, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { EpisodeResult } from "../lib/storyboard";
import {
  cancelAgentChatMessage,
  createAgentChatSession,
  listAgentChatSessions,
  loadAgentChatSession,
  sendAgentChatMessage,
  type AgentChatContext,
  type AgentChatSession,
} from "../lib/agentRuntimeApi";

export function SeriesAgentDrawer({ projectId, open, mode, episodes, context, onModeChange, onClose, onChanged }: {
  projectId: string;
  open: boolean;
  mode: "script" | "agent";
  episodes: EpisodeResult[];
  context: AgentChatContext;
  onModeChange: (mode: "script" | "agent") => void;
  onClose: () => void;
  onChanged?: () => void;
}) {
  const [session, setSession] = useState<AgentChatSession | null>(null);
  const [draft, setDraft] = useState("");
  const [width, setWidth] = useState(360);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [selectedEpisodeId, setSelectedEpisodeId] = useState(episodes[0]?.episodeId ?? "");
  const scrollRef = useRef<HTMLDivElement>(null);
  const notifiedUpdateMessages = useRef(new Set<string>());

  useEffect(() => {
    if (!open || mode !== "agent") return;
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
  }, [open, mode, projectId, context.stage]);

  useEffect(() => {
    if (!episodes.some((episode) => episode.episodeId === selectedEpisodeId)) setSelectedEpisodeId(episodes[0]?.episodeId ?? "");
  }, [episodes, selectedEpisodeId]);

  useEffect(() => {
    if (!open || !session || !["queued", "running"].includes(session.status)) return;
    const timer = window.setInterval(() => {
      void loadAgentChatSession(projectId, session.sessionId).then((next) => {
        setSession(next);
        const changed = next.messages.filter((message) => message.appliedUpdates?.length && !notifiedUpdateMessages.current.has(message.messageId));
        changed.forEach((message) => notifiedUpdateMessages.current.add(message.messageId));
        if (changed.length) onChanged?.();
      }).catch(() => undefined);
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
  const selectedEpisode = episodes.find((episode) => episode.episodeId === selectedEpisodeId) ?? episodes[0];
  return <aside className={`series-agent-drawer ${mode === "script" ? "script-mode" : ""}`} style={{ width }} aria-label="全集右侧工具">
    <button className="series-agent-resizer" aria-label="调整聊天栏宽度" onMouseDown={startResize} />
    <header className="series-agent-drawer-head">
      <div><span>{mode === "script" ? <BookOpen size={17} /> : <Bot size={17} />}</span><div><strong>{mode === "script" ? "剧本查阅" : "全集 Agent"}</strong><small>{mode === "script" ? "正式分集剧本 · 只读" : "讨论与建议模式"}</small></div></div>
      <div>{mode === "agent" && <button title="新建对话" onClick={() => void newSession()} disabled={busy || Boolean(running)}><MessageSquarePlus size={16} /></button>}<button title="关闭抽屉" onClick={onClose}><PanelRightClose size={17} /></button></div>
    </header>
    <div className="series-drawer-mode-tabs"><button className={mode === "script" ? "active" : ""} onClick={() => onModeChange("script")}><BookOpen size={14} />剧本</button><button className={mode === "agent" ? "active" : ""} onClick={() => onModeChange("agent")}><Bot size={14} />Agent</button></div>
    {mode === "script" ? <div className="series-script-reader">
      <label><span>查阅分集</span><select value={selectedEpisode?.episodeId ?? ""} onChange={(event) => setSelectedEpisodeId(event.target.value)}>{episodes.map((episode) => <option value={episode.episodeId} key={episode.episodeId}>{episode.episodeId} · {episode.title}</option>)}</select></label>
      {selectedEpisode ? <article><header><strong>{selectedEpisode.episodeId} · {selectedEpisode.title}</strong><span>{selectedEpisode.characterCount.toLocaleString()} 字</span></header><pre>{selectedEpisode.sourceText}</pre></article> : <div className="series-agent-chat-empty"><BookOpen size={24} /><strong>尚无正式剧本</strong><span>导入并确认分集剧本后可在这里随时查阅。</span></div>}
      <footer><span>快捷修改与定位来源将在后续接入</span></footer>
    </div> : <>
    <div className="series-agent-context">{contextItems.map((item) => <span key={item}>{item}</span>)}</div>
    <div className="series-agent-chat-messages" ref={scrollRef}>
      {busy && !session && <div className="series-agent-chat-empty"><LoaderCircle className="spin" size={22} /><span>正在打开项目对话</span></div>}
      {session && !session.messages.length && <div className="series-agent-chat-empty"><Bot size={25} /><strong>可以开始讨论</strong><span>{chatHint(normalizedStage(context.stage))}</span></div>}
      {session?.messages.map((message) => <article key={message.messageId} className={`series-agent-message ${message.role}`}><span>{message.role === "user" ? "你" : "Agent"}</span><div>{message.content}{Boolean(message.appliedUpdates?.length) && <small className="series-agent-applied">已更新：{message.appliedUpdates?.join("、")}</small>}</div></article>)}
      {running && <article className="series-agent-message assistant pending"><span>Agent</span><div><LoaderCircle className="spin" size={15} />正在读取项目资料并回答...</div></article>}
    </div>
    {(error || session?.error) && <div className="series-agent-chat-error">{error || session?.error}</div>}
    <footer className="series-agent-composer">
      <textarea value={draft} onChange={(event) => setDraft(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); void send(); } }} placeholder="询问当前阶段、资产或场记问题" />
      <div><small>Enter 发送 · {chatHint(normalizedStage(context.stage))}</small>{running ? <button className="danger-button" onClick={() => void cancel()} disabled={busy}><Square size={14} />停止</button> : <button className="primary-button" onClick={() => void send()} disabled={busy || !draft.trim()}><Send size={15} />发送</button>}</div>
    </footer>
    </>}
  </aside>;
}

function messageOf(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}

function normalizedStage(stage: string) {
  return ["series-screenplay", "series-direction", "series-art", "series-assets", "series-continuity"].includes(stage) ? stage : "series-screenplay";
}

function chatHint(stage: string) {
  if (stage === "series-screenplay") return "明确要求时可修改正式分析";
  if (stage === "series-direction") return "明确要求时可修改正式导演指导";
  if (stage === "series-art") return "明确要求时可修改正式美术总指导";
  return "默认不修改正式数据";
}
