import { useEffect, useMemo, useState } from 'react';
import { CheckCircle2, PlugZap, Power, Search, ShieldCheck, Trash2, XCircle } from 'lucide-react';
import { toast } from 'sonner';

import { toolConnectionApi } from '@/api';
import type {
	ToolConnection,
	ToolConnectionAuditEvent,
	ToolConnectionInput,
	ToolConnectionRisk,
	ToolConnectionType,
} from '@/api/toolConnection';

const typeOptions: Array<{ value: ToolConnectionType; label: string }> = [
	{ value: 'ssh', label: 'SSH' },
	{ value: 'monitor', label: '监控' },
	{ value: 'log', label: '日志' },
	{ value: 'itsm', label: 'ITSM' },
	{ value: 'document_parser', label: '文档解析' },
	{ value: 'custom_api', label: '自定义 API' },
];

const riskOptions: Array<{ value: ToolConnectionRisk; label: string }> = [
	{ value: 'L0', label: 'L0 只读' },
	{ value: 'L1', label: 'L1 确认' },
	{ value: 'L2', label: 'L2 审批' },
	{ value: 'L3', label: 'L3 强审批' },
];

const defaultForm: ToolConnectionInput = {
	name: '',
	type: 'custom_api',
	description: '',
	endpoint: '',
	host: '',
	port: null,
	username: '',
	auth_type: 'none',
	secret: '',
	enabled: true,
	risk_level: 'L0',
	require_approval: false,
	scenarios: ['IT 运维助手'],
	agents: ['专业分析 Agent'],
};

function riskClass(risk: string) {
	if (risk === 'L3') return 'border-red-200 bg-red-50 text-red-700';
	if (risk === 'L2') return 'border-orange-200 bg-orange-50 text-orange-700';
	if (risk === 'L1') return 'border-amber-200 bg-amber-50 text-amber-700';
	return 'border-teal-200 bg-teal-50 text-teal-700';
}

function statusText(tool: ToolConnection) {
	if (!tool.enabled) return '未启用';
	if (tool.status === 'healthy') return '可用';
	if (tool.status === 'failed') return '异常';
	return '未测试';
}

function statusClass(tool: ToolConnection) {
	if (!tool.enabled) return 'border-slate-200 bg-slate-50 text-slate-500';
	if (tool.status === 'healthy') return 'border-teal-200 bg-teal-50 text-teal-700';
	if (tool.status === 'failed') return 'border-red-200 bg-red-50 text-red-700';
	return 'border-indigo-200 bg-indigo-50 text-indigo-700';
}

function inputClass() {
	return 'mt-1 h-10 w-full rounded-lg border bg-background px-3 text-xs text-foreground outline-none transition focus:border-ring focus:ring-2 focus:ring-ring/20';
}

function textToList(value: string) {
	return value.split(/[,，]/).map((item) => item.trim()).filter(Boolean);
}

function listToText(value: string[]) {
	return value.join('，');
}

function connectionTarget(tool: ToolConnection) {
	if (tool.host) return `${tool.username ? `${tool.username}@` : ''}${tool.host}:${tool.port ?? 22}`;
	return tool.endpoint || '-';
}

function formatDate(value: string | null) {
	if (!value) return '-';
	return new Date(value).toLocaleString();
}

export function ToolsPage() {
	const [tools, setTools] = useState<ToolConnection[]>([]);
	const [audit, setAudit] = useState<ToolConnectionAuditEvent[]>([]);
	const [form, setForm] = useState<ToolConnectionInput>(defaultForm);
	const [editingId, setEditingId] = useState<string | null>(null);
	const [search, setSearch] = useState('');
	const [loading, setLoading] = useState(true);
	const [saving, setSaving] = useState(false);
	const [testingId, setTestingId] = useState<string | null>(null);

	const load = async () => {
		const [nextTools, nextAudit] = await Promise.all([
			toolConnectionApi.list(),
			toolConnectionApi.audit(),
		]);
		setTools(nextTools);
		setAudit(nextAudit);
	};

	useEffect(() => {
		void load()
			.catch((error) => toast.error(error.message || '加载工具连接失败'))
			.finally(() => setLoading(false));
	}, []);

	const filteredTools = useMemo(() => {
		const keyword = search.trim().toLowerCase();
		if (!keyword) return tools;
		return tools.filter((tool) =>
			[
				tool.name,
				tool.description,
				tool.type,
				tool.endpoint ?? '',
				tool.host ?? '',
				...tool.scenarios,
				...tool.agents,
			].some((value) => value.toLowerCase().includes(keyword)),
		);
	}, [search, tools]);

	const selectTool = (tool: ToolConnection) => {
		setEditingId(tool.id);
		setForm({
			name: tool.name,
			type: tool.type,
			description: tool.description,
			endpoint: tool.endpoint ?? '',
			host: tool.host ?? '',
			port: tool.port,
			username: tool.username ?? '',
			auth_type: tool.auth_type,
			secret: '',
			enabled: tool.enabled,
			risk_level: tool.risk_level,
			require_approval: tool.require_approval,
			scenarios: tool.scenarios,
			agents: tool.agents,
		});
	};

	const resetForm = (nextForm: ToolConnectionInput = defaultForm) => {
		setEditingId(null);
		setForm(nextForm);
	};

	const save = async () => {
		if (!form.name.trim()) {
			toast.error('请填写工具名称');
			return;
		}
		setSaving(true);
		try {
			const body: ToolConnectionInput = {
				...form,
				name: form.name.trim(),
				description: form.description.trim(),
				endpoint: form.endpoint?.trim() || null,
				host: form.host?.trim() || null,
				username: form.username?.trim() || null,
				secret: form.secret || null,
			};
			if (editingId) {
				const updateBody = { ...body };
				if (!form.secret?.trim()) delete updateBody.secret;
				await toolConnectionApi.update(editingId, updateBody);
				toast.success('工具连接已更新');
			} else {
				await toolConnectionApi.create(body);
				toast.success('工具连接已保存');
			}
			resetForm();
			await load();
		} catch (error) {
			toast.error(error instanceof Error ? error.message : '保存失败');
		} finally {
			setSaving(false);
		}
	};

	const saveAndTest = async () => {
		if (!form.name.trim()) {
			toast.error('请填写工具名称');
			return;
		}
		setSaving(true);
		try {
			const body: ToolConnectionInput = {
				...form,
				name: form.name.trim(),
				description: form.description.trim(),
				endpoint: form.endpoint?.trim() || null,
				host: form.host?.trim() || null,
				username: form.username?.trim() || null,
				secret: form.secret || null,
			};
			let saved: ToolConnection;
			if (editingId) {
				const updateBody = { ...body };
				if (!form.secret?.trim()) delete updateBody.secret;
				saved = await toolConnectionApi.update(editingId, updateBody);
			} else {
				saved = await toolConnectionApi.create(body);
				setEditingId(saved.id);
			}
			setTestingId(saved.id);
			const result = await toolConnectionApi.test(saved.id);
			if (result.ok) toast.success(result.message);
			else toast.error(result.message);
			await load();
		} catch (error) {
			toast.error(error instanceof Error ? error.message : '保存或测试失败');
		} finally {
			setSaving(false);
			setTestingId(null);
		}
	};

	const testTool = async (tool: ToolConnection) => {
		setTestingId(tool.id);
		try {
			const result = await toolConnectionApi.test(tool.id);
			if (result.ok) toast.success(result.message);
			else toast.error(result.message);
			await load();
		} catch (error) {
			toast.error(error instanceof Error ? error.message : '测试失败');
		} finally {
			setTestingId(null);
		}
	};

	const toggleTool = async (tool: ToolConnection) => {
		await toolConnectionApi.update(tool.id, { enabled: !tool.enabled });
		await load();
	};

	const deleteTool = async (tool: ToolConnection) => {
		await toolConnectionApi.remove(tool.id);
		if (editingId === tool.id) resetForm();
		await load();
		toast.success('工具连接已删除');
	};

	return (
		<div className="grid h-full grid-rows-[96px_1fr] gap-4">
			<section className="flex items-center justify-between rounded-2xl border bg-card px-6 shadow-sm">
				<div>
					<h1 className="text-3xl font-black tracking-tight text-foreground">工具连接中心</h1>
					<p className="mt-2 text-sm text-muted-foreground">管理 Agent 可调用的企业系统：连接、测试、授权、风险分级、审批与审计。</p>
				</div>
				<div className="flex gap-2">
					<button disabled className="inline-flex h-10 items-center gap-2 rounded-lg border bg-secondary px-4 text-sm font-bold text-muted-foreground opacity-70">
						<PlugZap className="size-4" /> MCP 接入
					</button>
					<button onClick={() => resetForm()} className="inline-flex h-10 items-center gap-2 rounded-lg bg-primary px-4 text-sm font-black text-primary-foreground">
						新增工具连接
					</button>
				</div>
			</section>

			<section className="grid min-h-0 grid-cols-[1fr_372px] gap-4">
				<div className="overflow-hidden rounded-2xl border bg-card shadow-sm">
					<div className="flex items-center justify-between border-b p-4">
						<div>
							<h2 className="text-base font-black text-foreground">已接入工具</h2>
							<p className="mt-1 text-xs text-muted-foreground">通过右侧统一创建入口选择工具类型；可创建多条 SSH 连接来管理多台服务器。</p>
						</div>
						<label className="flex w-80 items-center gap-2 rounded-lg border bg-background px-3 py-2 text-xs text-muted-foreground">
							<Search className="size-4" />
							<input
								value={search}
								onChange={(event) => setSearch(event.target.value)}
								placeholder="搜索工具、场景、Agent..."
								className="min-w-0 flex-1 bg-transparent text-foreground outline-none placeholder:text-muted-foreground"
							/>
						</label>
					</div>
					<div className="overflow-auto">
						<table className="w-full border-collapse text-sm">
							<thead className="text-left text-[11px] uppercase tracking-wider text-muted-foreground">
								<tr className="border-b">
									<th className="p-4">工具</th>
									<th className="p-4">类型</th>
									<th className="p-4">可用场景</th>
									<th className="p-4">可用 Agent</th>
									<th className="p-4">风险</th>
									<th className="p-4">状态</th>
									<th className="p-4">操作</th>
								</tr>
							</thead>
							<tbody>
								{loading ? (
									<tr><td className="p-8 text-center text-slate-400" colSpan={7}>加载工具连接...</td></tr>
								) : filteredTools.length === 0 ? (
									<tr><td className="p-8 text-center text-slate-400" colSpan={7}>暂无匹配工具</td></tr>
								) : filteredTools.map((tool) => (
									<tr key={tool.id} onClick={() => selectTool(tool)} className="cursor-pointer border-b transition hover:bg-accent/50">
										<td className="p-4">
											<div className="flex items-center gap-3">
												<div className="grid size-9 shrink-0 place-items-center rounded-lg bg-primary font-black text-primary-foreground">{tool.name[0]}</div>
												<div className="min-w-0">
													<div className="font-bold text-foreground">{tool.name}</div>
													<div className="mt-1 max-w-64 truncate text-xs text-muted-foreground">{connectionTarget(tool)}</div>
													{tool.description && <div className="mt-1 max-w-64 truncate text-[11px] text-muted-foreground">{tool.description}</div>}
												</div>
											</div>
										</td>
										<td className="p-4 text-foreground">{typeOptions.find((item) => item.value === tool.type)?.label ?? tool.type}</td>
										<td className="p-4">
											<div className="flex flex-wrap gap-1">
												{tool.scenarios.map((scene) => (
													<span key={scene} className="rounded-full border bg-secondary px-2 py-1 text-xs font-bold text-secondary-foreground">{scene}</span>
												))}
											</div>
										</td>
										<td className="p-4 text-foreground">{tool.agents.join('，') || '-'}</td>
										<td className="p-4"><span className={`rounded-full border px-2 py-1 text-xs font-bold ${riskClass(tool.risk_level)}`}>{riskOptions.find((item) => item.value === tool.risk_level)?.label}</span></td>
										<td className="p-4">
											<div className="space-y-1">
												<span className={`inline-flex rounded-full border px-2 py-1 text-xs font-bold ${statusClass(tool)}`}>{statusText(tool)}</span>
												<div className="text-[11px] text-muted-foreground">{formatDate(tool.last_tested_at)}</div>
											</div>
										</td>
										<td className="p-4">
											<div className="flex items-center gap-2" onClick={(event) => event.stopPropagation()}>
												<button onClick={() => testTool(tool)} className="grid size-8 place-items-center rounded-lg border bg-background text-foreground hover:bg-accent" title="测试连接">
													{testingId === tool.id ? '...' : <CheckCircle2 className="size-4" />}
												</button>
												<button onClick={() => toggleTool(tool)} className="grid size-8 place-items-center rounded-lg border bg-background text-foreground hover:bg-accent" title={tool.enabled ? '停用' : '启用'}>
													<Power className="size-4" />
												</button>
												<button onClick={() => deleteTool(tool)} className="grid size-8 place-items-center rounded-lg border border-red-200 bg-red-50 text-red-700 hover:bg-red-100" title="删除">
													<Trash2 className="size-4" />
												</button>
											</div>
										</td>
									</tr>
								))}
							</tbody>
						</table>
					</div>
				</div>

				<aside className="min-h-0 overflow-auto rounded-2xl border bg-card p-4 shadow-sm">
					<div className="flex items-center justify-between">
						<h2 className="text-base font-black text-foreground">{editingId ? '编辑工具连接' : '新增工具连接'}</h2>
						{editingId && <button onClick={() => resetForm()} className="text-xs font-bold text-primary">新建</button>}
					</div>
					<div className="mt-4 space-y-3">
						<div>
							<label className="text-xs text-muted-foreground">工具名称</label>
							<input value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} className={inputClass()} placeholder="如：Prometheus 查询" />
						</div>
						<div className="grid grid-cols-2 gap-2">
							<div>
								<label className="text-xs text-muted-foreground">工具类型</label>
								<select value={form.type} onChange={(event) => setForm({ ...form, type: event.target.value as ToolConnectionType })} className={inputClass()}>
									{typeOptions.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
								</select>
							</div>
							<div>
								<label className="text-xs text-muted-foreground">风险等级</label>
								<select value={form.risk_level} onChange={(event) => setForm({ ...form, risk_level: event.target.value as ToolConnectionRisk })} className={inputClass()}>
									{riskOptions.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
								</select>
							</div>
						</div>
						<div>
							<label className="text-xs text-muted-foreground">连接地址</label>
							<input value={form.endpoint ?? ''} onChange={(event) => setForm({ ...form, endpoint: event.target.value })} className={inputClass()} placeholder={form.type === 'ssh' ? '可选：ssh://root@10.0.0.1:22，或直接填下面主机/端口' : 'https://api.example.com/health'} />
						</div>
						<div className="grid grid-cols-[1fr_84px] gap-2">
							<div>
								<label className="text-xs text-muted-foreground">主机</label>
								<input value={form.host ?? ''} onChange={(event) => setForm({ ...form, host: event.target.value })} className={inputClass()} placeholder="10.100.30.5" />
							</div>
							<div>
								<label className="text-xs text-muted-foreground">端口</label>
								<input value={form.port ?? ''} onChange={(event) => setForm({ ...form, port: event.target.value ? Number(event.target.value) : null })} className={inputClass()} placeholder="22" />
							</div>
						</div>
						<div className="grid grid-cols-2 gap-2">
							<div>
								<label className="text-xs text-muted-foreground">用户名</label>
								<input value={form.username ?? ''} onChange={(event) => setForm({ ...form, username: event.target.value })} className={inputClass()} placeholder="可选" />
							</div>
							<div>
								<label className="text-xs text-muted-foreground">认证方式</label>
								<select value={form.auth_type} onChange={(event) => setForm({ ...form, auth_type: event.target.value })} className={inputClass()}>
									<option value="none">无</option>
									<option value="password">密码</option>
									<option value="bearer">Bearer Token</option>
									<option value="api_key">API Key</option>
									<option value="ssh_key">SSH Key</option>
								</select>
							</div>
						</div>
						<div>
							<label className="text-xs text-muted-foreground">
								{form.auth_type === 'password' ? '密码' : '密钥 / Token'}
							</label>
							<input
								value={form.secret ?? ''}
								onChange={(event) => setForm({ ...form, secret: event.target.value })}
								className={inputClass()}
								type="password"
								placeholder={
									form.auth_type === 'password'
										? '填写 SSH 登录密码；留空不更新已有密码'
										: form.type === 'ssh'
											? 'SSH key 文件路径或私钥内容；留空不更新'
											: '留空则不更新已有密钥'
								}
							/>
						</div>
						{form.type === 'ssh' && (
							<div className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-800">
								聊天调用 SSH 时使用这里已启用的服务器。测试连接会使用用户名和密码/SSH Key 真实登录验证；MVP 仅允许只读诊断命令。
							</div>
						)}
						<div>
							<label className="text-xs text-muted-foreground">描述</label>
							<textarea value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} className="mt-1 min-h-20 w-full rounded-lg border bg-background px-3 py-2 text-xs text-foreground outline-none transition focus:border-ring focus:ring-2 focus:ring-ring/20" />
						</div>
						<div>
							<label className="text-xs text-muted-foreground">可用场景</label>
							<input value={listToText(form.scenarios)} onChange={(event) => setForm({ ...form, scenarios: textToList(event.target.value) })} className={inputClass()} placeholder="IT 运维助手，合同法务初审" />
						</div>
						<div>
							<label className="text-xs text-muted-foreground">可用 Agent</label>
							<input value={listToText(form.agents)} onChange={(event) => setForm({ ...form, agents: textToList(event.target.value) })} className={inputClass()} placeholder="专业分析 Agent，报告 Agent" />
						</div>
						<div className="grid grid-cols-2 gap-2">
							<label className="flex items-center gap-2 rounded-lg border bg-background px-3 py-2 text-xs text-foreground">
								<input type="checkbox" checked={form.enabled} onChange={(event) => setForm({ ...form, enabled: event.target.checked })} />
								启用
							</label>
							<label className="flex items-center gap-2 rounded-lg border bg-background px-3 py-2 text-xs text-foreground">
								<input type="checkbox" checked={form.require_approval} onChange={(event) => setForm({ ...form, require_approval: event.target.checked })} />
								需要审批
							</label>
						</div>
						<div className="rounded-2xl border bg-background p-4">
							<div className="flex items-center gap-2 text-sm font-bold text-foreground"><ShieldCheck className="size-4 text-primary" /> 调用治理</div>
							<p className="mt-2 text-xs leading-5 text-muted-foreground">当前版本已记录创建、更新、删除、测试动作；聊天 Agent 已可读取启用的 SSH 连接并执行只读诊断。</p>
						</div>
						<div className="flex gap-2">
							<button onClick={saveAndTest} disabled={saving || testingId !== null} className="h-10 flex-1 rounded-lg border bg-background text-sm font-bold text-foreground disabled:opacity-40">保存并测试</button>
							<button onClick={save} disabled={saving} className="h-10 flex-1 rounded-lg bg-primary text-sm font-black text-primary-foreground disabled:opacity-60">{saving ? '保存中...' : '保存'}</button>
						</div>
					</div>

					<div className="mt-5 border-t pt-4">
						<h3 className="text-sm font-black text-foreground">最近审计</h3>
						<div className="mt-3 space-y-2">
							{audit.slice(0, 5).map((event) => (
								<div key={event.id} className="rounded-xl border bg-background p-3">
									<div className="flex items-center gap-2 text-xs font-bold text-foreground">
										{event.action === 'test' && event.message.includes('失败') ? <XCircle className="size-3 text-red-600" /> : <CheckCircle2 className="size-3 text-teal-600" />}
										{event.message}
									</div>
									<div className="mt-1 text-[11px] text-muted-foreground">{formatDate(event.created_at)}</div>
								</div>
							))}
						</div>
					</div>
				</aside>
			</section>
		</div>
	);
}
