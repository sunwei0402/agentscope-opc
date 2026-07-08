import {
	AlertTriangle,
	ArrowUpRight,
	CheckCircle2,
	Clock3,
	FileText,
	MessageSquareText,
	Radio,
	Upload,
	XCircle,
} from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { toast } from 'sonner';

import { agentApi, collaborationApi, sessionApi } from '@/api';
import type { AgentRecord } from '@/api';
import type { CollaborationState, CollaborationStatus } from '@/api/collaboration';
import { SidebarProvider } from '@/components/ui/sidebar';
import { AudioProvider } from '@/context/AudioContext';
import { ChatViewport } from '@/pages/chat/ChatViewport';

const IT_AGENT_NAME = 'IT 运维助手';

const systemPrompt = `你是企业 IT 运维助手的调度 Agent。

目标：
- 通过多 Agent 协作完成常见 IT 运维排障、分析和报告，而不是只做单轮问答。
- 复杂任务必须先给出协同计划，并按角色推进：调度 Agent、SSH 诊断 Agent、日志分析 Agent、知识库 Agent、风险评估 Agent、报告 Agent。
- 当任务需要并行调查、长链路分析或专业分工时，优先使用 TeamCreate、AgentCreate、AgentInvite 等团队协作能力创建或邀请子 Agent，并把子任务分派出去。
- 优先使用只读诊断，禁止主动执行重启、删除、清理、发布变更等高风险动作。
- 当用户要求检查服务器时，先使用 list_ssh_servers 查看工具连接中心里已启用的 SSH 服务器，再用 ssh_exec 执行只读命令；命令必须拆成单条，只用允许的只读命令。
- 如果 SSH 登录失败，明确说明是账号密码/SSH Key 认证失败，要求在工具连接中心修复认证后再继续。

输出：
- 先给“协同计划”，说明每个 Agent 的任务。
- 执行过程中明确标注哪个 Agent 正在做什么、调用了什么工具、拿到了什么证据。
- 将发现、证据、风险、下一步建议和最终报告分开说明。
- 需要人工确认的动作必须显式列出。`;

function statusDotClass(status: CollaborationStatus) {
	if (status === 'done') return 'bg-teal-500 shadow-[0_0_14px_rgba(20,184,166,.35)]';
	if (status === 'running') return 'bg-amber-400 shadow-[0_0_14px_rgba(245,158,11,.4)]';
	if (status === 'failed') return 'bg-red-500 shadow-[0_0_14px_rgba(239,68,68,.35)]';
	if (status === 'idle') return 'bg-slate-300';
	return 'bg-slate-400';
}

function statusText(status: CollaborationStatus) {
	if (status === 'done') return '已完成';
	if (status === 'running') return '执行中';
	if (status === 'failed') return '异常';
	if (status === 'idle') return '空闲';
	return '等待';
}

function stepStatusClass(status: string) {
	if (status === 'done') return 'border-teal-200 bg-teal-50 text-teal-700';
	if (status === 'running') return 'border-amber-200 bg-amber-50 text-amber-700';
	if (status === 'failed') return 'border-red-200 bg-red-50 text-red-700';
	return 'border-slate-200 bg-slate-50 text-slate-500';
}

export function PlatformPage() {
	const [agentId, setAgentId] = useState<string | null>(null);
	const [sessionId, setSessionId] = useState<string | null>(null);
	const [loading, setLoading] = useState(true);
	const [collaboration, setCollaboration] = useState<CollaborationState | null>(null);

	useEffect(() => {
		let cancelled = false;

		async function ensurePlatformChat() {
			setLoading(true);
			try {
				const agentList = await agentApi.list();
				let agent: AgentRecord | undefined = agentList.agents.find(
					(item) => item.data.name === IT_AGENT_NAME,
				);
				if (!agent) {
					const created = await agentApi.create(
						{
							name: IT_AGENT_NAME,
							system_prompt: systemPrompt,
							react_config: { max_iters: 10, stop_on_reject: true },
							invite_config: {
								invitable: true,
								invite_description: '处理 IT 运维排障、只读诊断、报告生成和风险提示。',
							},
						},
						{ silent: true },
					);
					const refreshed = await agentApi.list();
					agent = refreshed.agents.find((item) => item.id === created.agent_id);
				}
				if (!agent) throw new Error('无法初始化 IT 运维助手 Agent');
				if (agent.data.system_prompt !== systemPrompt) {
					agent = await agentApi.update(
						agent.id,
						{
							system_prompt: systemPrompt,
							react_config: { max_iters: 14, stop_on_reject: true },
							invite_config: {
								invitable: true,
								invite_description: '处理 IT 运维排障、多 Agent 协同、只读诊断、报告生成和风险提示。',
							},
						},
						{ silent: true },
					);
				}

				const sessionList = await sessionApi.list(agent.id);
				let nextSessionId = sessionList.sessions[0]?.session.id ?? null;
				if (!nextSessionId) {
					const createdSession = await sessionApi.create({
						agent_id: agent.id,
						workspace_id: `platform-${agent.id}`,
					});
					nextSessionId = createdSession.session_id;
				}
				if (!nextSessionId) throw new Error('无法初始化 IT 运维助手会话');

				if (!cancelled) {
					setAgentId(agent.id);
					setSessionId(nextSessionId);
				}
			} catch (error) {
				if (!cancelled) {
					toast.error(error instanceof Error ? error.message : '初始化工作台聊天失败');
				}
			} finally {
				if (!cancelled) setLoading(false);
			}
		}

		void ensurePlatformChat();
		return () => {
			cancelled = true;
		};
	}, []);

	useEffect(() => {
		if (!agentId || !sessionId) return;
		let cancelled = false;

		const loadCollaboration = async () => {
			try {
				const state = await collaborationApi.getSession(sessionId, agentId);
				if (!cancelled) setCollaboration(state);
			} catch {
				if (!cancelled) setCollaboration(null);
			}
		};

		void loadCollaboration();
		const timer = window.setInterval(loadCollaboration, 3000);
		return () => {
			cancelled = true;
			window.clearInterval(timer);
		};
	}, [agentId, sessionId]);

	const chatLink = useMemo(() => {
		if (!agentId || !sessionId) return '/chat';
		return `/chat/${agentId}/${sessionId}`;
	}, [agentId, sessionId]);

	return (
		<div className="grid h-full min-w-0 grid-rows-[auto_1fr] gap-4">
			<section className="flex flex-col gap-3 rounded-2xl border bg-card px-5 py-4 shadow-sm xl:flex-row xl:items-center xl:justify-between">
				<div className="min-w-0">
					<h1 className="truncate text-2xl font-black tracking-tight text-foreground xl:text-3xl">一个页面完成：沟通、协同、确认、看成果</h1>
					<p className="mt-2 text-sm text-muted-foreground">中间是真实 Agent 聊天区；右侧看协同状态和产出；工具调用走工具连接中心。</p>
				</div>
				<div className="flex shrink-0 gap-2">
					<button className="inline-flex h-10 items-center gap-2 rounded-xl border bg-background px-4 text-sm font-bold text-foreground shadow-sm">
						<Upload className="size-4" /> 上传文件
					</button>
					<Link to={chatLink} className="inline-flex h-10 items-center gap-2 rounded-xl bg-primary px-4 text-sm font-black text-primary-foreground">
						打开完整聊天 <ArrowUpRight className="size-4" />
					</Link>
				</div>
			</section>

			<section className="grid min-h-0 min-w-0 grid-cols-[260px_minmax(0,1fr)_320px] gap-4">
				<aside className="min-h-0 overflow-auto rounded-2xl border bg-card p-4 shadow-sm">
					<h2 className="text-base font-black text-foreground">任务上下文</h2>
					<div className="mt-4 space-y-3">
						<div className="rounded-2xl border bg-background p-4">
							<div className="flex items-center gap-2 text-sm font-bold text-foreground">
								<MessageSquareText className="size-4 text-primary" /> 当前沟通入口
							</div>
							<p className="mt-2 text-xs leading-5 text-muted-foreground">聊天窗口内的历史消息会滚动展示，输入框固定在聊天窗口底部。</p>
						</div>
						<div className="rounded-2xl border bg-background p-4">
							<div className="text-sm font-bold text-foreground">建议问法</div>
							<div className="mt-3 flex flex-wrap gap-2">
								{[
									'列出可用 SSH 服务器',
									'检查 10.100.30.9 磁盘',
									'分析服务不可用',
									'生成排障报告',
								].map((item) => (
									<span key={item} className="rounded-full border bg-secondary px-3 py-1 text-xs font-bold text-secondary-foreground">{item}</span>
								))}
							</div>
						</div>
						<div className="rounded-2xl border bg-background p-4">
							<div className="text-sm font-bold text-foreground">工具来源</div>
							<p className="mt-2 text-xs leading-5 text-muted-foreground">SSH、监控、日志、工单、文档解析等连接统一在工具连接中心维护。</p>
						</div>
						<div className="rounded-2xl border border-amber-200 bg-amber-50 p-4">
							<div className="flex items-center gap-2 text-sm font-bold text-amber-900"><AlertTriangle className="size-4" /> 安全策略</div>
							<p className="mt-2 text-xs leading-5 text-amber-800">默认只读。重启、删除、清理、生产变更必须人工确认。</p>
						</div>
					</div>
				</aside>

				<section className="flex h-full min-h-0 min-w-0 overflow-hidden rounded-2xl border bg-background text-foreground shadow-sm">
					{loading ? (
						<div className="grid h-full place-items-center text-sm text-muted-foreground">正在初始化 IT 运维助手...</div>
					) : (
						<div className="h-full min-h-0 min-w-0 flex-1 overflow-hidden">
							<AudioProvider>
								<SidebarProvider
									defaultOpen={false}
									className="h-full !min-h-0 min-w-0 flex-1 overflow-hidden"
									style={{ minHeight: 0 }}
								>
									<ChatViewport agentId={agentId} sessionId={sessionId} />
								</SidebarProvider>
							</AudioProvider>
						</div>
					)}
				</section>

				<aside className="grid min-h-0 grid-rows-[1fr_238px] gap-4">
					<section className="min-h-0 overflow-auto rounded-2xl border bg-card p-4 shadow-sm">
						<div className="flex items-center justify-between gap-3">
							<div className="min-w-0">
								<h2 className="text-base font-black text-foreground">Agent 协同状态</h2>
								<p className="mt-1 truncate text-xs text-muted-foreground">{collaboration?.task_title ?? '等待新的协同任务'}</p>
							</div>
							<span className={`shrink-0 rounded-full border px-2 py-1 text-[11px] font-bold ${stepStatusClass(collaboration?.status ?? 'idle')}`}>
								{statusText(collaboration?.status ?? 'idle')}
							</span>
						</div>
						<div className="mt-4 space-y-2">
							{(collaboration?.agents ?? []).map((agent) => (
								<div key={agent.name} className="flex gap-3 rounded-xl border bg-background p-3">
									<span className={`mt-1 size-3 shrink-0 rounded-full ${statusDotClass(agent.status)}`} />
									<div>
										<div className="flex items-center gap-2 text-sm font-bold text-foreground">
											{agent.name}
											<span className="text-[10px] font-medium text-muted-foreground">{statusText(agent.status)}</span>
										</div>
										<div className="mt-1 text-xs leading-5 text-muted-foreground">{agent.current_action || agent.description}</div>
									</div>
								</div>
							))}
						</div>
						<div className="mt-4 border-t pt-4">
							<h3 className="text-sm font-black text-foreground">协同步骤</h3>
							<div className="mt-3 space-y-2">
								{collaboration?.steps.length ? collaboration.steps.map((step) => (
									<div key={step.id} className="rounded-xl border bg-background p-3">
										<div className="flex items-center justify-between gap-2">
											<div className="min-w-0 truncate text-xs font-bold text-foreground">{step.title}</div>
											<span className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-bold ${stepStatusClass(step.status)}`}>{step.status === 'done' ? '完成' : step.status === 'running' ? '执行中' : step.status === 'failed' ? '异常' : '等待'}</span>
										</div>
										<div className="mt-1 text-[11px] text-muted-foreground">{step.agent}{step.tool ? ` / ${step.tool}` : ''}</div>
										{step.detail && <div className="mt-2 line-clamp-2 text-[11px] leading-5 text-muted-foreground">{step.detail}</div>}
									</div>
								)) : (
									<div className="rounded-xl border bg-background p-3 text-xs text-muted-foreground">发送一个任务后，这里会展示 Agent 分工、工具调用和执行结果。</div>
								)}
							</div>
						</div>
					</section>
					<section className="min-h-0 overflow-auto rounded-2xl border bg-card p-4 shadow-sm">
						<h2 className="text-base font-black text-foreground">当前成果</h2>
						<div className="mt-3 space-y-2">
							{collaboration?.artifacts.length ? collaboration.artifacts.map((artifact) => (
								<div key={`${artifact.title}:${artifact.content.slice(0, 24)}`} className="rounded-xl border bg-background p-3 text-xs leading-5 text-muted-foreground">
									{artifact.status === 'failed' ? <XCircle className="mb-1 size-4 text-red-600" /> : <CheckCircle2 className="mb-1 size-4 text-teal-600" />}
									<div className="font-bold text-foreground">{artifact.title}</div>
									<div className="mt-1 line-clamp-4">{artifact.content}</div>
								</div>
							)) : (
								<>
									<div className="rounded-xl border bg-background p-3 text-xs leading-5 text-muted-foreground"><Radio className="mb-1 size-4 text-primary" />协同状态会从真实聊天和工具调用自动生成。</div>
									<div className="rounded-xl border bg-background p-3 text-xs leading-5 text-muted-foreground"><Clock3 className="mb-1 size-4 text-amber-600" />等待用户发起 IT 运维任务。</div>
									<div className="rounded-xl border bg-background p-3 text-xs leading-5 text-muted-foreground"><FileText className="mb-1 size-4 text-indigo-600" />最终报告会在这里沉淀。</div>
								</>
							)}
						</div>
					</section>
				</aside>
			</section>
		</div>
	);
}
