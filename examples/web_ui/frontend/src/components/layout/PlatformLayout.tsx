import {
	Bell,
	BookOpen,
	ClipboardCheck,
	Database,
	FileText,
	LayoutDashboard,
	Search,
	Settings,
	ShieldCheck,
	Wrench,
} from 'lucide-react';
import { useEffect, useState, type ReactNode } from 'react';
import { NavLink, Outlet } from 'react-router-dom';

const DESIGN_WIDTH = 1440;
const DESIGN_HEIGHT = 900;

const navItems = [
	{ to: '/platform', label: 'MVP 工作台', icon: LayoutDashboard },
	{ to: '/chat', label: '任务详情', icon: FileText },
	{ to: '/knowledge', label: '知识库', icon: Database },
	{ to: '/tools', label: '工具连接中心', icon: Wrench },
	{ to: '/schedule', label: '审批审计', icon: ClipboardCheck },
	{ to: '/credential', label: '模型与凭证', icon: ShieldCheck },
	{ to: '/setup', label: '系统设置', icon: Settings },
];

const scenarios = [
	{ name: 'IT 运维助手', desc: '服务不可用、响应慢、日志报错、磁盘告警。', active: true },
	{ name: '合同法务初审', desc: '合同上传、条款抽取、风险识别、审查报告。' },
];

function SidebarLink({ to, label, icon: Icon }: (typeof navItems)[number]) {
	return (
		<NavLink
			to={to}
			className={({ isActive }) =>
				`flex h-10 items-center gap-2 rounded-lg px-3 text-sm transition ${
					isActive
						? 'bg-primary text-primary-foreground shadow-sm'
						: 'text-muted-foreground hover:bg-accent hover:text-accent-foreground'
				}`
			}
		>
			<Icon className="size-4" />
			<span>{label}</span>
		</NavLink>
	);
}

function getScale() {
	if (typeof window === 'undefined') return 1;
	return Math.min(window.innerWidth / DESIGN_WIDTH, window.innerHeight / DESIGN_HEIGHT);
}

function useFixedCanvasScale() {
	const [scale, setScale] = useState(getScale);

	useEffect(() => {
		const update = () => setScale(getScale());
		update();
		window.addEventListener('resize', update);
		return () => window.removeEventListener('resize', update);
	}, []);

	return scale;
}

export function PlatformShell({ children }: { children?: ReactNode }) {
	const scale = useFixedCanvasScale();

	return (
		<div className="flex h-screen w-screen items-start justify-center overflow-hidden bg-background text-foreground">
			<div
				className="overflow-hidden"
				style={{
					width: DESIGN_WIDTH * scale,
					height: DESIGN_HEIGHT * scale,
				}}
			>
			<div
				className="grid h-[900px] w-[1440px] origin-top-left grid-cols-[240px_1fr] grid-rows-[68px_1fr] gap-3 p-4"
				style={{ transform: `scale(${scale})` }}
			>
				<header className="col-span-2 flex items-center justify-between rounded-xl border bg-card px-5 shadow-sm">
					<div className="flex items-center gap-3">
						<div className="relative size-10 rounded-xl bg-primary after:absolute after:inset-2.5 after:rounded-full after:border-[3px] after:border-primary-foreground" />
						<div>
							<div className="text-lg font-black tracking-tight text-foreground">AgentScope Enterprise MVP</div>
							<div className="text-xs text-muted-foreground">企业多 Agent 协同平台</div>
						</div>
					</div>
					<div className="flex min-w-[360px] items-center gap-2 rounded-full border bg-background px-4 py-2 text-sm text-muted-foreground">
						<Search className="size-4" />
						<span>搜索任务、Agent、知识库、工具...</span>
					</div>
					<div className="flex items-center gap-3 text-sm text-muted-foreground">
						<span className="rounded-full bg-secondary px-3 py-1 text-secondary-foreground">内测环境</span>
						<Bell className="size-4" />
						<div className="grid size-9 place-items-center rounded-full bg-primary font-bold text-primary-foreground">A</div>
					</div>
				</header>

				<aside className="rounded-xl border bg-card p-4 shadow-sm">
					<div className="mb-2 px-3 text-[11px] font-black uppercase tracking-[.18em] text-muted-foreground">功能区</div>
					<nav className="space-y-1">
						{navItems.map((item) => (
							<SidebarLink key={item.to} {...item} />
						))}
					</nav>

					<div className="mb-2 mt-6 px-3 text-[11px] font-black uppercase tracking-[.18em] text-muted-foreground">场景快捷入口</div>
					<div className="space-y-2">
						{scenarios.map((scenario) => (
							<div
								key={scenario.name}
								className={`rounded-xl border p-3 ${
									scenario.active ? 'bg-secondary' : 'bg-background'
								}`}
							>
								<div className="text-sm font-bold text-foreground">{scenario.name}</div>
								<div className="mt-1 text-xs leading-5 text-muted-foreground">{scenario.desc}</div>
							</div>
						))}
					</div>

					<div className="mt-6 rounded-xl border bg-background p-3">
						<div className="flex items-center gap-2 text-sm font-bold text-foreground">
							<BookOpen className="size-4 text-primary" />
							MVP 范围
						</div>
						<div className="mt-2 text-xs leading-5 text-muted-foreground">先验证对话入口、Agent 进度、工具确认、成果报告和审计记录。</div>
					</div>
				</aside>

				<main className="h-full min-h-0 overflow-hidden rounded-xl border bg-card p-4 shadow-sm">
					{children ?? <Outlet />}
				</main>
			</div>
			</div>
		</div>
	);
}

export function PlatformLayout() {
	return <PlatformShell />;
}
