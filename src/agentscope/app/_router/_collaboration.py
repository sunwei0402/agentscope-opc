# -*- coding: utf-8 -*-
"""Collaboration projection router for enterprise multi-agent workspace."""
from __future__ import annotations

import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from ..deps import get_current_user_id, get_message_bus, get_storage
from ..message_bus import MessageBus, MessageBusKeys
from ..storage import StorageBase


collaboration_router = APIRouter(
    prefix="/collaboration",
    tags=["collaboration"],
)

AgentWorkStatus = Literal["waiting", "running", "done", "failed", "idle"]
StepStatus = Literal["waiting", "running", "done", "failed"]


class CollaborationAgent(BaseModel):
    """Projected worker/role status for the workspace panel."""

    name: str
    role: str
    status: AgentWorkStatus = "waiting"
    current_action: str = ""
    description: str = ""
    evidence_count: int = 0


class CollaborationStep(BaseModel):
    """Projected collaboration step from real chat/tool traces."""

    id: str
    agent: str
    title: str
    status: StepStatus
    detail: str = ""
    tool: str | None = None


class CollaborationArtifact(BaseModel):
    """Projected task output/artifact."""

    title: str
    type: str
    content: str
    status: StepStatus = "done"


class CollaborationState(BaseModel):
    """Aggregated multi-agent collaboration view for one session."""

    task_title: str
    status: AgentWorkStatus
    summary: str
    agents: list[CollaborationAgent]
    steps: list[CollaborationStep]
    artifacts: list[CollaborationArtifact]
    is_running: bool = False
    message_count: int = 0


ROLE_BLUEPRINTS: list[dict[str, str]] = [
    {
        "name": "调度 Agent",
        "role": "orchestrator",
        "description": "理解目标、拆解任务、协调专业 Agent。",
    },
    {
        "name": "SSH 诊断 Agent",
        "role": "ssh",
        "description": "通过工具连接中心执行只读主机诊断。",
    },
    {
        "name": "日志分析 Agent",
        "role": "log",
        "description": "分析系统日志、服务日志和错误线索。",
    },
    {
        "name": "知识库 Agent",
        "role": "knowledge",
        "description": "检索 SOP、历史故障和内部文档。",
    },
    {
        "name": "浏览器操作 Agent",
        "role": "browser",
        "description": "访问内部运维平台、监控面板和 Web 系统。",
    },
    {
        "name": "风险评估 Agent",
        "role": "risk",
        "description": "识别高风险动作，提出审批和人工确认建议。",
    },
    {
        "name": "报告 Agent",
        "role": "report",
        "description": "汇总证据链、结论、建议和工单草稿。",
    },
]


def _as_dict(value: Any) -> dict[str, Any]:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return value
    return {}


def _content_blocks(message: Any) -> list[dict[str, Any]]:
    data = _as_dict(message)
    content = data.get("content")
    return content if isinstance(content, list) else []


def _message_role(message: Any) -> str:
    return str(_as_dict(message).get("role") or "")


def _block_text(block: dict[str, Any]) -> str:
    text = block.get("text")
    if isinstance(text, str):
        return text
    output = block.get("output")
    if isinstance(output, list):
        return "\n".join(_block_text(item) for item in output if isinstance(item, dict))
    if output is not None:
        try:
            return json.dumps(output, ensure_ascii=False)
        except TypeError:
            return str(output)
    return ""


def _trim(text: str, length: int = 180) -> str:
    compact = " ".join(text.split())
    return compact[:length] + ("..." if len(compact) > length else "")


def _tool_agent(tool_name: str) -> str | None:
    team_tools = {
        "TeamCreate",
        "AgentCreate",
        "AgentInvite",
        "TeamSay",
        "AgentDelete",
        "TeamDelete",
    }
    if tool_name in team_tools:
        return "调度 Agent"
    if tool_name in {"list_ssh_servers", "ssh_exec"}:
        return "SSH 诊断 Agent"
    if "log" in tool_name.lower() or "journal" in tool_name.lower():
        return "日志分析 Agent"
    if "knowledge" in tool_name.lower() or "search" in tool_name.lower():
        return "知识库 Agent"
    if tool_name.startswith("mcp__browser") or "browser" in tool_name.lower():
        return "浏览器操作 Agent"
    return None


def _step_title(block: dict[str, Any], fallback: str) -> str:
    name = str(block.get("name") or fallback)
    if name == "list_ssh_servers":
        return "列出可用 SSH 服务器"
    if name == "ssh_exec":
        raw = block.get("input")
        try:
            payload = json.loads(raw) if isinstance(raw, str) else raw
        except json.JSONDecodeError:
            payload = {}
        if isinstance(payload, dict) and payload.get("command"):
            return f"执行只读诊断：{payload['command']}"
        return "执行 SSH 只读诊断"
    return f"调用工具：{name}"


def _latest_user_task(messages: list[Any]) -> str:
    for message in reversed(messages):
        if _message_role(message) != "user":
            continue
        for block in _content_blocks(message):
            text = _block_text(block)
            if text:
                return _trim(text, 48)
    return "等待新的协同任务"


def _build_projection(messages: list[Any], is_running: bool) -> CollaborationState:
    agents = {
        item["name"]: CollaborationAgent(
            name=item["name"],
            role=item["role"],
            status="waiting",
            description=item["description"],
        )
        for item in ROLE_BLUEPRINTS
    }
    steps: list[CollaborationStep] = []
    artifacts: list[CollaborationArtifact] = []

    task_title = _latest_user_task(messages)
    has_user_message = any(_message_role(message) == "user" for message in messages)
    has_assistant_text = False
    has_failure = False
    tool_calls: dict[str, CollaborationStep] = {}

    if has_user_message:
        agents["调度 Agent"].status = "done"
        agents["调度 Agent"].current_action = "已接收用户目标并进入协同编排"
        steps.append(
            CollaborationStep(
                id="task-intake",
                agent="调度 Agent",
                title="接收并理解任务",
                status="done",
                detail=task_title,
            ),
        )

    for message_index, message in enumerate(messages):
        role = _message_role(message)
        for block_index, block in enumerate(_content_blocks(message)):
            block_type = block.get("type")
            if role == "assistant" and block_type == "thinking":
                agents["调度 Agent"].evidence_count += 1
                if is_running:
                    agents["调度 Agent"].current_action = "正在拆解任务和选择执行路径"
            elif role == "assistant" and block_type == "tool_call":
                tool_name = str(block.get("name") or "tool")
                agent_name = _tool_agent(tool_name)
                if agent_name is None:
                    continue
                status_value: StepStatus = (
                    "done" if block.get("state") == "finished" else "running"
                )
                step = CollaborationStep(
                    id=str(block.get("id") or f"tool-{message_index}-{block_index}"),
                    agent=agent_name,
                    title=_step_title(block, tool_name),
                    status=status_value,
                    detail=_trim(str(block.get("input") or "")),
                    tool=tool_name,
                )
                steps.append(step)
                tool_calls[step.id] = step
                agents[agent_name].status = "running" if status_value == "running" else "done"
                agents[agent_name].current_action = step.title
                agents[agent_name].evidence_count += 1
            elif role == "assistant" and block_type == "tool_result":
                tool_name = str(block.get("name") or "tool")
                agent_name = _tool_agent(tool_name)
                if agent_name is None:
                    continue
                result_state = block.get("state")
                status_value = "failed" if result_state == "error" else "done"
                text = _trim(_block_text(block), 240)
                step_id = str(block.get("id") or f"result-{message_index}-{block_index}")
                if step_id in tool_calls:
                    tool_calls[step_id].status = status_value
                    tool_calls[step_id].detail = text
                else:
                    steps.append(
                        CollaborationStep(
                            id=f"{step_id}-result",
                            agent=agent_name,
                            title=f"读取工具结果：{tool_name}",
                            status=status_value,
                            detail=text,
                            tool=tool_name,
                        ),
                    )
                agents[agent_name].status = "failed" if status_value == "failed" else "done"
                agents[agent_name].current_action = "已返回工具执行结果"
                agents[agent_name].evidence_count += 1
                has_failure = has_failure or status_value == "failed" or "Permission denied" in text
            elif role == "assistant" and block_type == "text":
                text = _block_text(block)
                if not text:
                    continue
                has_assistant_text = True
                lower_text = text.lower()
                if any(keyword in text for keyword in ["风险", "审批", "确认", "只读", "禁止"]):
                    agents["风险评估 Agent"].status = "done"
                    agents["风险评估 Agent"].current_action = "已完成风险和审批判断"
                if any(keyword in text for keyword in ["报告", "总结", "诊断结果", "根因", "建议"]):
                    agents["报告 Agent"].status = "done"
                    agents["报告 Agent"].current_action = "已生成阶段性结论"
                    artifacts.append(
                        CollaborationArtifact(
                            title="协同诊断结论",
                            type="report",
                            content=_trim(text, 360),
                            status="done",
                        ),
                    )
                if "journalctl" in lower_text or "日志" in text:
                    agents["日志分析 Agent"].status = (
                        "done" if not is_running else agents["日志分析 Agent"].status
                    )
                    agents["日志分析 Agent"].current_action = "已识别日志分析需求"
                if "知识库" in text or "SOP" in text.upper():
                    agents["知识库 Agent"].status = (
                        "done" if not is_running else agents["知识库 Agent"].status
                    )
                    agents["知识库 Agent"].current_action = "已识别知识库检索需求"

    if has_assistant_text and not artifacts:
        artifacts.append(
            CollaborationArtifact(
                title="最新 Agent 回复",
                type="answer",
                content=_trim(
                    "\n".join(
                        _block_text(block)
                        for message in reversed(messages)
                        if _message_role(message) == "assistant"
                        for block in _content_blocks(message)
                        if block.get("type") == "text"
                    ),
                    360,
                ),
            ),
        )

    if is_running:
        for agent in agents.values():
            if agent.status == "waiting":
                agent.status = "waiting"
        active = next((item for item in reversed(steps) if item.status == "running"), None)
        if active and active.agent in agents:
            agents[active.agent].status = "running"
    else:
        for agent in agents.values():
            if agent.status == "running":
                agent.status = "done"
        if has_user_message and agents["报告 Agent"].status == "waiting" and has_assistant_text:
            agents["报告 Agent"].status = "done"
            agents["报告 Agent"].current_action = "已完成本轮答复"

    state_status: AgentWorkStatus
    if is_running:
        state_status = "running"
    elif has_failure:
        state_status = "failed"
    elif has_assistant_text:
        state_status = "done"
    elif has_user_message:
        state_status = "waiting"
    else:
        state_status = "idle"

    summary = {
        "running": "协同任务执行中，正在等待 Agent 或工具返回结果。",
        "failed": "协同任务已返回异常线索，需要修复连接或人工确认后继续。",
        "done": "本轮协同已完成，结果已沉淀到聊天和成果区。",
        "waiting": "任务已进入队列，等待 Agent 继续处理。",
        "idle": "还没有新的协同任务。",
    }[state_status]

    return CollaborationState(
        task_title=task_title,
        status=state_status,
        summary=summary,
        agents=list(agents.values()),
        steps=steps[-12:],
        artifacts=artifacts[-4:],
        is_running=is_running,
        message_count=len(messages),
    )


@collaboration_router.get(
    "/session/{session_id}",
    response_model=CollaborationState,
)
async def get_session_collaboration(
    session_id: str,
    agent_id: str = Query(description="Agent the session belongs to."),
    user_id: str = Depends(get_current_user_id),
    storage: StorageBase = Depends(get_storage),
    message_bus: MessageBus = Depends(get_message_bus),
) -> CollaborationState:
    """Return a real-time collaboration projection for a chat session."""
    existing = await storage.get_session(user_id, agent_id, session_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session '{session_id}' not found.",
        )

    messages = await storage.list_messages(user_id, session_id, offset=0, limit=120)
    is_running = await message_bus.is_locked(MessageBusKeys.session_lock(session_id))
    return _build_projection(messages, is_running)
