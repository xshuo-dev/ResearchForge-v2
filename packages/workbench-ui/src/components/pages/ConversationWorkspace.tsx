import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import type {
  ConversationMessage,
  ConfirmPlanResult,
  RfEvent,
  TaskPlan,
} from "../../../../contracts/ts/index";
import { useWorkbench } from "../WorkbenchContext";
import { useAsync } from "../../lib/useAsync";
import { Icon } from "../../lib/icons";
import { eventTone, formatBytes, formatClock, stateLabel, stateTone } from "../../lib/format";
import { PageBody } from "./Page";
import { DataCard, EmptyState, ErrorState, LoadingState, StatusBadge, type BadgeTone } from "../ui/Data";
import { Button, IconButton } from "../ui/Button";
import { Select } from "../ui/Form";

const EXAMPLE_GOALS = [
  "帮我创建一个计算机科学本科毕业论文项目，研究方向是人工智能在软件工程中的应用。",
  "创建一个硕士论文项目，研究方向是大语言模型在医疗问答中的可信评估。",
  "创建一个文献综述项目，围绕零信任架构的研究现状做梳理。",
];

type RuntimeState = "checking" | "live" | "disconnected";

type Phase =
  | "empty"
  | "ready"
  | "sending"
  | "streaming"
  | "planning"
  | "executing"
  | "waiting-approval"
  | "completed"
  | "failed"
  | "runtime-disconnected";

const PHASE_META: Record<Phase, { label: string; tone: BadgeTone }> = {
  empty: { label: "等待输入", tone: "mute" },
  ready: { label: "就绪", tone: "info" },
  sending: { label: "发送中", tone: "accent" },
  streaming: { label: "流式生成", tone: "accent" },
  planning: { label: "规划任务", tone: "accent" },
  executing: { label: "执行中", tone: "info" },
  "waiting-approval": { label: "等待授权", tone: "warn" },
  completed: { label: "已完成", tone: "ok" },
  failed: { label: "失败", tone: "bad" },
  "runtime-disconnected": { label: "执行器未连接", tone: "warn" },
};

const MODEL_OPTIONS = [
  { value: "auto", label: "自动（默认）" },
  { value: "deepseek", label: "DeepSeek" },
  { value: "openai", label: "OpenAI" },
  { value: "anthropic", label: "Anthropic Claude" },
  { value: "gemini", label: "Google Gemini" },
  { value: "glm", label: "智谱 GLM" },
  { value: "qwen", label: "Qwen" },
  { value: "custom", label: "自定义端点" },
];

export default function ConversationWorkspace() {
  const { live, navigate, notify } = useWorkbench();

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ConversationMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [plan, setPlan] = useState<TaskPlan | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [created, setCreated] = useState<ConfirmPlanResult | null>(null);
  const [phaseError, setPhaseError] = useState<string | null>(null);
  const [modelChoice, setModelChoice] = useState("auto");

  const [selectedAgentId, setSelectedAgentId] = useState("");
  const [agentPrompt, setAgentPrompt] = useState("");
  const [activeTaskId, setActiveTaskId] = useState<string | null>(null);
  const [runningAgent, setRunningAgent] = useState(false);

  const [runtimeState, setRuntimeState] = useState<RuntimeState>("checking");
  const [rightCollapsed, setRightCollapsed] = useState(false);
  const [events, setEvents] = useState<RfEvent[]>([]);
  const [activeProjectId, setActiveProjectId] = useState<string | null>(null);

  const eventUnsubRef = useRef<(() => void) | null>(null);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const conversations = useAsync(async () => (live ? await live.listConversations() : []), [live]);
  const agents = useAsync(async () => (live ? await live.listAgents() : []), [live]);
  const projects = useAsync(async () => (live ? await live.listProjects() : []), [live]);
  const tasks = useAsync(async () => (live ? await live.listTasks(activeProjectId ?? undefined) : []), [live, activeProjectId]);
  const files = useAsync(async () => (live && activeProjectId ? await live.listProjectFiles(activeProjectId) : []), [live, activeProjectId]);
  const approvals = useAsync(async () => (live ? await live.listApprovals("pending") : []), [live]);

  const checkRuntime = useCallback(async () => {
    if (!live || !live.runtimeInfo) {
      setRuntimeState("disconnected");
      return;
    }
    setRuntimeState("checking");
    try {
      const info = await live.runtimeInfo();
      setRuntimeState(info.status === "live" ? "live" : "disconnected");
    } catch {
      setRuntimeState("disconnected");
    }
  }, [live]);

  useEffect(() => {
    void checkRuntime();
  }, [checkRuntime]);
  const openConversation = useCallback(async (id: string) => {
    setSelectedId(id);
    setPlan(null);
    setCreated(null);
    setPhaseError(null);
    setEvents([]);
    if (!live) return;
    try {
      const result = await live.getConversation(id);
      setMessages(result.messages);
      if (result.conversation.projectId) setActiveProjectId(result.conversation.projectId);
    } catch (error) {
      setPhaseError(live.errorMessage(error));
      setMessages([]);
    }
  }, [live]);

  const newConversation = useCallback(() => {
    setSelectedId(null);
    setMessages([]);
    setPlan(null);
    setCreated(null);
    setPhaseError(null);
    setEvents([]);
    setActiveProjectId(null);
    setInput("");
  }, []);

  const send = useCallback(async () => {
    const content = input.trim();
    if (!content || sending) return;
    if (!live) {
      setPhaseError("本地运行时未连接，无法发送消息。请先启动本地执行器。");
      return;
    }
    setSending(true);
    setPhaseError(null);
    setPlan(null);
    setCreated(null);

    let convId = selectedId;
    try {
      if (!convId) {
        const conv = await live.createConversation(content.slice(0, 28) || "新对话");
        convId = conv.conversationId;
        setSelectedId(convId);
      }
      const optimistic: ConversationMessage = {
        messageId: "local-" + Date.now(),
        conversationId: convId,
        role: "user",
        content,
        meta: {},
        createdAt: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, optimistic]);
      setInput("");

      const result = await live.sendConversationMessage(convId, content);
      setMessages((prev) => [
        ...prev.filter((m) => m.messageId !== optimistic.messageId),
        result.userMessage,
        result.assistantMessage,
      ]);
      if (result.plan && result.plan.tasks.length > 0) setPlan(result.plan);
      if (result.conversation.projectId) setActiveProjectId(result.conversation.projectId);
      conversations.reload();
    } catch (error) {
      setPhaseError(live.errorMessage(error));
      setMessages((prev) => prev.filter((m) => !m.messageId.startsWith("local-")));
    } finally {
      setSending(false);
    }
  }, [input, sending, selectedId, live, conversations]);

  const confirm = useCallback(async () => {
    if (!selectedId || !live || !plan) return;
    setConfirming(true);
    setPhaseError(null);
    try {
      const result = await live.confirmConversationPlan(selectedId, plan);
      setCreated(result);
      setPlan(null);
      setMessages((prev) => [...prev, result.message]);
      if (result.project.id) setActiveProjectId(result.project.id);
      tasks.reload();
      files.reload();
      approvals.reload();
      conversations.reload();
      notify({ tone: "ok", title: "项目已创建", message: result.project.name });
    } catch (error) {
      setPhaseError(live.errorMessage(error));
    } finally {
      setConfirming(false);
    }
  }, [selectedId, live, plan, tasks, files, approvals, conversations, notify]);

  const startEventStream = useCallback(
    async (taskId: string) => {
      if (!live) return;
      try {
        const unsub = await live.subscribeEvents(taskId, (event) => {
          setEvents((prev) => [...prev, event]);
        });
        eventUnsubRef.current = unsub;
      } catch {
        setEvents((prev) => [
          ...prev,
          {
            schema: "rf.task.event.v1",
            task_id: taskId,
            seq: prev.length + 1,
            ts: new Date().toISOString(),
            type: "stream.error",
            source: "ui",
            payload: { message: "事件流订阅失败" },
          } as unknown as RfEvent,
        ]);
      }
    },
    [live],
  );

  const runAgent = useCallback(
    async (agentId: string, prompt: string, projectId: string) => {
      if (!live) {
        setPhaseError("本地运行时未连接，无法调度 Agent。");
        return;
      }
      if (!projectId) {
        setPhaseError("当前没有可用项目，请先创建或选择一个项目。");
        return;
      }
      setRunningAgent(true);
      setPhaseError(null);
      setEvents([]);
      try {
        const result = await live.runAgent(agentId, {
          projectId,
          prompt,
          title: agentId + " task",
          approvalMode: "always",
          maxIterations: 8,
          timeoutSeconds: 900,
        });
        setActiveTaskId(result.taskId);
        await startEventStream(result.taskId);
        tasks.reload();
        approvals.reload();
        files.reload();
        if (pollRef.current) clearInterval(pollRef.current);
        pollRef.current = setInterval(() => {
          tasks.reload();
          approvals.reload();
          files.reload();
        }, 2500);
      } catch (error) {
        setPhaseError(live.errorMessage(error));
        setRunningAgent(false);
      }
    },
    [live, startEventStream, tasks, approvals, files],
  );


  const decideApproval = useCallback(
    async (approvalId: string, decision: "approve" | "deny") => {
      if (!live) return;
      try {
        await live.decideApproval(approvalId, decision);
        approvals.reload();
        files.reload();
      } catch (error) {
        setPhaseError(live.errorMessage(error));
      }
    },
    [live, approvals, files],
  );

  const stop = useCallback(() => {
    setSending(false);
    setRunningAgent(false);
    if (pollRef.current) {
      clearInterval(pollRef.current);
      pollRef.current = null;
    }
    if (eventUnsubRef.current) {
      eventUnsubRef.current();
      eventUnsubRef.current = null;
    }
    setActiveTaskId(null);
    notify({ tone: "warn", title: "已停止当前任务" });
  }, [notify]);

  useEffect(() => {
    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
      if (eventUnsubRef.current) eventUnsubRef.current();
    };
  }, []);
  const phase = useMemo<Phase>(() => {
    if (phaseError) return "failed";
    if ((approvals.data ?? []).some((a) => a.decision === "pending")) return "waiting-approval";
    if (runningAgent) return "executing";
    if (confirming) return "planning";
    if (sending) return "streaming";
    if (created) return "completed";
    if (runtimeState === "disconnected") return "runtime-disconnected";
    if (messages.length === 0 && !selectedId) return "empty";
    return "ready";
  }, [phaseError, approvals.data, runningAgent, confirming, sending, created, runtimeState, messages.length, selectedId]);

  const agentOptions = useMemo(
    () => (agents.data ?? []).map((a) => ({ value: a.id, label: a.name })),
    [agents.data],
  );

  const activeProject = useMemo(
    () => (projects.data ?? []).find((p) => p.id === activeProjectId) ?? null,
    [projects.data, activeProjectId],
  );

  return (
    <PageBody padded={false}>
      <div className={["rf-conv-layout", rightCollapsed ? "is-right-collapsed" : ""].filter(Boolean).join(" ")}>
        {/* ---------------------------------------------------------- left rail */}
        <aside className="rf-conv-rail">
          <Button variant="primary" block icon="plus" onClick={() => void newConversation()}>
            新建对话
          </Button>

          <DataCard title="历史对话" icon="chat" padded={false}>
            {conversations.loading ? (
              <LoadingState label="加载对话…" />
            ) : conversations.error ? (
              <ErrorState message={conversations.error} onRetry={() => void conversations.reload()} />
            ) : (conversations.data ?? []).length === 0 ? (
              <EmptyState icon="chat" title="暂无对话" message="点击「新建对话」开始研究" />
            ) : (
              <ul className="rf-conv-list">
                {(conversations.data ?? []).map((conv) => (
                  <li key={conv.conversationId}>
                    <button
                      type="button"
                      className={["rf-conv-item", selectedId === conv.conversationId ? "is-active" : ""].filter(Boolean).join(" ")}
                      onClick={() => void openConversation(conv.conversationId)}
                    >
                      <span className="rf-conv-item-title">{conv.title}</span>
                      <span className="rf-conv-msg-time">{formatClock(conv.updatedAt)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </DataCard>

          <DataCard title="快捷入口" icon="grid" padded={false}>
            <div className="rf-conv-quick">
              <button type="button" className="rf-conv-quick-item" onClick={() => navigate("/projects")}>
                <Icon name="projects" size={15} />研究项目
              </button>
              <button type="button" className="rf-conv-quick-item" onClick={() => navigate("/agent")}>
                <Icon name="agent" size={15} />Agent 管理
              </button>
              <button type="button" className="rf-conv-quick-item" onClick={() => navigate("/models")}>
                <Icon name="model" size={15} />模型中心
              </button>
              <button type="button" className="rf-conv-quick-item" onClick={() => navigate("/skills")}>
                <Icon name="skills" size={15} />工具与 Skills
              </button>
              <button type="button" className="rf-conv-quick-item" onClick={() => navigate("/settings")}>
                <Icon name="settings" size={15} />系统设置
              </button>
            </div>
          </DataCard>
        </aside>
        {/* ---------------------------------------------------------- center */}
        <section className="rf-conv-center">
          <div className="rf-conv-stage">
            <StatusBadge tone={PHASE_META[phase].tone} label={PHASE_META[phase].label} dot />
            <span className="rf-conv-stage-model">
              <Icon name="model" size={14} />
              {modelChoice === "auto" ? "自动路由" : modelChoice}
            </span>
            {activeTaskId ? (
              <span className="rf-conv-stage-task">
                <Icon name="activity" size={14} />
                任务 {activeTaskId.slice(0, 8)}
              </span>
            ) : null}
            <IconButton
              icon={rightCollapsed ? "chevronRight" : "chevronLeft"}
              size="sm"
              variant="plain"
              title={rightCollapsed ? "展开右侧面板" : "折叠右侧面板"}
              onClick={() => setRightCollapsed((v) => !v)}
            />
          </div>

          {runtimeState === "checking" ? (
            <div className="rf-conv-notice rf-conv-notice--mute">
              <Icon name="info" size={16} />
              <span className="rf-conv-notice-body">正在检测本地运行时…</span>
            </div>
          ) : null}

          {runtimeState === "disconnected" ? (
            <div className="rf-conv-notice rf-conv-notice--warn">
              <Icon name="alert" size={16} />
              <div className="rf-conv-notice-body">
                <strong>本地执行器未连接</strong>
                <span>仍可输入消息、创建和保存对话。需要调用模型或执行工具时，请先启动本地运行时。</span>
                <Button variant="subtle" size="sm" icon="refresh" onClick={() => void checkRuntime()}>
                  重新检测
                </Button>
              </div>
            </div>
          ) : null}

          {phaseError ? (
            <div className="rf-conv-notice rf-conv-notice--bad">
              <Icon name="alert" size={16} />
              <div className="rf-conv-notice-body">
                <strong className="rf-conv-notice-error">执行失败</strong>
                <span className="rf-conv-notice-error">{phaseError}</span>
              </div>
            </div>
          ) : null}

          <div className="rf-conv-messages">
            {messages.length === 0 ? (
              <EmptyState
                icon="spark"
                title="开始你的研究对话"
                message="用自然语言描述研究目标，ResearchForge 将自动规划任务并调度专业 Agent。"
                action={
                  <div className="rf-conv-examples">
                    {EXAMPLE_GOALS.map((goal) => (
                      <button key={goal} type="button" className="rf-conv-example" onClick={() => setInput(goal)}>
                        {goal}
                      </button>
                    ))}
                  </div>
                }
              />
            ) : (
              <ul className="rf-conv-thread">
                {messages.map((msg) => (
                  <li key={msg.messageId} className={["rf-conv-msg", msg.role === "user" ? "rf-conv-msg--user" : ""].filter(Boolean).join(" ")}>
                    <div className="rf-conv-msg-head">
                      <span className="rf-conv-msg-role">{msg.role === "user" ? "我" : "Agent"}</span>
                      <span className="rf-conv-msg-time">{formatClock(msg.createdAt)}</span>
                    </div>
                    <div className="rf-conv-msg-body">{msg.content}</div>
                  </li>
                ))}
                {sending ? (
                  <li className="rf-conv-msg rf-conv-msg--pending">
                    <div className="rf-conv-msg-head">
                      <span className="rf-conv-msg-role">Agent</span>
                    </div>
                    <div className="rf-conv-msg-body">
                      <span className="rf-conv-stream-dots">
                        <span /><span /><span />
                      </span>
                    </div>
                  </li>
                ) : null}
              </ul>
            )}
          </div>

          {plan ? (
            <DataCard
              title="研究计划"
              subtitle="确认后将创建真实项目与任务"
              icon="research"
              tone="accent"
              actions={<StatusBadge tone="warn" label="待确认" dot />}
            >
              <dl className="rf-conv-plan-fields">
                <div><dt>项目名称</dt><dd>{plan.projectTitle}</dd></div>
                <div><dt>研究方向</dt><dd>{plan.researchDirection}</dd></div>
                <div><dt>学科</dt><dd>{plan.discipline}</dd></div>
                <div><dt>学位</dt><dd>{plan.degree}</dd></div>
              </dl>
              <ul className="rf-conv-tasks">
                {plan.tasks.map((task, index) => (
                  <li key={task.id}>
                    <span className="rf-conv-task-index">{index + 1}</span>
                    <span className="rf-conv-task-title">{task.title}</span>
                    <StatusBadge tone="info" label={task.agent} />
                  </li>
                ))}
              </ul>
              <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
                <Button variant="primary" icon="check" loading={confirming} onClick={() => void confirm()}>
                  确认并创建项目
                </Button>
                <Button variant="ghost" onClick={() => setPlan(null)}>取消</Button>
              </div>
            </DataCard>
          ) : null}

          {created ? (
            <DataCard title="项目已创建" icon="check" tone="ok" actions={<StatusBadge tone="ok" label="完成" dot />}>
              <p className="rf-conv-created-title">{created.project.name}</p>
              <p className="rf-conv-muted">工作区：{created.project.root}</p>
              <ul className="rf-conv-tasks">
                {created.tasks.map((task, index) => (
                  <li key={task.taskId}>
                    <span className="rf-conv-task-index">{index + 1}</span>
                    <span className="rf-conv-task-title">{task.title}</span>
                    <StatusBadge tone="info" label={task.agent} />
                  </li>
                ))}
              </ul>
              <div style={{ display: "flex", gap: 8, marginTop: 12 }}>
                <Button variant="secondary" icon="projects" onClick={() => navigate("/projects")}>打开项目</Button>
                <Button variant="secondary" icon="thesis" onClick={() => navigate("/thesis")}>论文工作区</Button>
              </div>
            </DataCard>
          ) : null}

          {/* Composer — always visible, regardless of runtime state */}
          <div className="rf-conv-composer">
            <div className="rf-conv-composer-top">
              <Select
                options={MODEL_OPTIONS}
                value={modelChoice}
                onChange={(event) => setModelChoice(event.target.value)}
                className="rf-conv-agent-select"
              />
              <StatusBadge tone={PHASE_META[phase].tone} label={PHASE_META[phase].label} dot />
            </div>
            <div className="rf-conv-composer-row">
              <IconButton
                icon="upload"
                size="sm"
                variant="plain"
                title="附件"
                onClick={() => fileInputRef.current?.click()}
              />
              <input
                ref={fileInputRef}
                type="file"
                hidden
                onChange={(event) => {
                  void event.target.value;
                  event.target.value = "";
                }}
              />
              <textarea
                className="rf-conv-textarea"
                value={input}
                placeholder={
                  live
                    ? "描述你的研究目标或任务，Enter 发送，Shift+Enter 换行…"
                    : "描述你的研究目标…（本地运行时未连接，可先输入并保存对话）"
                }
                onChange={(event) => setInput(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                    event.preventDefault();
                    void send();
                  }
                }}
              />
              {sending ? (
                <IconButton icon="stop" size="md" variant="primary" title="停止生成" onClick={() => void stop()} />
              ) : (
                <Button variant="primary" icon="play" disabled={!input.trim()} onClick={() => void send()}>
                  发送
                </Button>
              )}
            </div>
          </div>
        </section>
        {/* --------------------------------------------------------- right panel */}
        {!rightCollapsed ? (
          <aside className="rf-conv-right">
            <DataCard title="当前项目" icon="projects" padded={false}>
              {activeProject ? (
                <div className="rf-conv-kv">
                  <StatusBadge tone="info" label={activeProject.name} dot />
                  <span className="rf-conv-muted">{activeProject.root}</span>
                </div>
              ) : (
                <EmptyState icon="projects" title="未选择项目" message="创建或选择对话后自动关联项目" />
              )}
            </DataCard>

            <DataCard title="任务执行计划" icon="research" padded={false}>
              {plan ? (
                <ul className="rf-conv-tasks">
                  {plan.tasks.map((task, index) => (
                    <li key={task.id}>
                      <span className="rf-conv-task-index">{index + 1}</span>
                      <span className="rf-conv-task-title">{task.title}</span>
                    </li>
                  ))}
                </ul>
              ) : tasks.loading ? (
                <LoadingState label="加载任务…" />
              ) : (tasks.data ?? []).length === 0 ? (
                <EmptyState icon="research" title="暂无任务" message="发送消息或调度 Agent 后生成任务" />
              ) : (
                <ul className="rf-conv-tasks">
                  {(tasks.data ?? []).map((task) => (
                    <li key={task.id}>
                      <span className="rf-conv-task-index">·</span>
                      <span className="rf-conv-task-title">{task.title}</span>
                      <StatusBadge tone={stateTone(task.state) as BadgeTone} label={stateLabel(task.state)} />
                    </li>
                  ))}
                </ul>
              )}
            </DataCard>

            <DataCard title="调度 Agent" icon="agent" padded={false}>
              <div className="rf-conv-agent-select">
                <Select
                  options={agentOptions}
                  value={selectedAgentId}
                  onChange={(event) => setSelectedAgentId(event.target.value)}
                />
              </div>
              <textarea
                className="rf-conv-agent-prompt"
                value={agentPrompt}
                placeholder="输入 Agent 任务指令…"
                onChange={(event) => setAgentPrompt(event.target.value)}
              />
              <Button
                variant="primary"
                block
                icon="play"
                loading={runningAgent}
                disabled={!selectedAgentId || !agentPrompt.trim() || !activeProjectId}
                onClick={() => void runAgent(selectedAgentId, agentPrompt, activeProjectId ?? "")}
              >
                {runningAgent ? "执行中…" : "运行 Agent"}
              </Button>
              {!activeProjectId ? (
                <p className="rf-conv-muted">需要先创建或选择项目才能调度 Agent。</p>
              ) : null}
            </DataCard>

            <DataCard title="工具调用记录" icon="activity" padded={false}>
              {events.length === 0 ? (
                <EmptyState icon="activity" title="暂无工具调用" message="Agent 执行时将实时显示工具事件" />
              ) : (
                <ul className="rf-conv-events">
                  {[...events].reverse().slice(0, 50).map((ev, index) => (
                    <li key={index} className="rf-conv-event">
                      <StatusBadge tone={eventTone(ev.type) as BadgeTone} label={ev.type} />
                      <span className="rf-conv-event-time">{formatClock(ev.ts)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </DataCard>

            <DataCard title="文件变更" icon="file" padded={false}>
              {files.loading ? (
                <LoadingState label="加载文件…" />
              ) : (files.data ?? []).length === 0 ? (
                <EmptyState icon="file" title="暂无文件" message={activeProjectId ? "项目工作区暂无文件" : "选择项目后查看文件"} />
              ) : (
                <ul className="rf-conv-files">
                  {(files.data ?? []).sort((a, b) => (b.modifiedMs ?? 0) - (a.modifiedMs ?? 0)).map((f) => (
                    <li key={f.path} className="rf-conv-file">
                      <Icon name="file" size={14} />
                      <span className="rf-conv-file-name">{f.path}</span>
                      <span className="rf-conv-event-time">{formatBytes(f.bytes)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </DataCard>

            <DataCard
              title="审批请求"
              icon="shield"
              padded={false}
              actions={<StatusBadge tone={(approvals.data ?? []).length > 0 ? "warn" : "mute"} label={String((approvals.data ?? []).length)} />}
            >
              {approvals.loading ? (
                <LoadingState label="加载审批…" />
              ) : (approvals.data ?? []).length === 0 ? (
                <EmptyState icon="shield" title="无待审批" message="高风险操作将在此等待授权" />
              ) : (
                <ul className="rf-conv-approvals">
                  {(approvals.data ?? []).map((ap) => (
                    <li key={ap.approvalId} className="rf-conv-approval">
                      <div className="rf-conv-approval-head">
                        <StatusBadge tone="warn" label={ap.kind} dot />
                        <span className="rf-conv-event-time">{formatClock(ap.requestedAt)}</span>
                      </div>
                      <div className="rf-conv-approval-actions">
                        <Button variant="primary" size="sm" icon="check" onClick={() => void decideApproval(ap.approvalId, "approve")}>
                          允许
                        </Button>
                        <Button variant="danger" size="sm" icon="close" onClick={() => void decideApproval(ap.approvalId, "deny")}>
                          拒绝
                        </Button>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </DataCard>
          </aside>
        ) : null}
      </div>
    </PageBody>
  );
}
