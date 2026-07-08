# -*- coding: utf-8 -*-
"""Tool connection router for enterprise scenario tools."""
from __future__ import annotations

import asyncio
import json
import os
import socket
import shutil
from datetime import datetime, timezone
from typing import Any, Literal
from urllib.parse import urlparse
from urllib.request import Request as UrlRequest
from urllib.request import urlopen
from uuid import uuid4

import redis.asyncio as redis
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from ..deps import get_current_user_id


tool_connection_router = APIRouter(
    prefix="/tool-connections",
    tags=["tool-connections"],
)

ToolType = Literal[
    "ssh",
    "monitor",
    "log",
    "itsm",
    "document_parser",
    "custom_api",
]
RiskLevel = Literal["L0", "L1", "L2", "L3"]
ConnectionStatus = Literal["untested", "healthy", "failed"]

_redis_client: redis.Redis | None = None


class ToolConnectionCreate(BaseModel):
    """Request body for creating a tool connection."""

    name: str = Field(min_length=1, max_length=80)
    type: ToolType = "custom_api"
    description: str = ""
    endpoint: str | None = None
    host: str | None = None
    port: int | None = Field(default=None, ge=1, le=65535)
    username: str | None = None
    auth_type: str = "none"
    secret: str | None = None
    enabled: bool = True
    risk_level: RiskLevel = "L0"
    require_approval: bool = False
    scenarios: list[str] = Field(default_factory=list)
    agents: list[str] = Field(default_factory=list)


class ToolConnectionUpdate(BaseModel):
    """Request body for updating a tool connection."""

    name: str | None = Field(default=None, min_length=1, max_length=80)
    type: ToolType | None = None
    description: str | None = None
    endpoint: str | None = None
    host: str | None = None
    port: int | None = Field(default=None, ge=1, le=65535)
    username: str | None = None
    auth_type: str | None = None
    secret: str | None = None
    enabled: bool | None = None
    risk_level: RiskLevel | None = None
    require_approval: bool | None = None
    scenarios: list[str] | None = None
    agents: list[str] | None = None


class ToolConnection(BaseModel):
    """Public tool connection record."""

    id: str
    name: str
    type: ToolType
    description: str = ""
    endpoint: str | None = None
    host: str | None = None
    port: int | None = None
    username: str | None = None
    auth_type: str = "none"
    secret_set: bool = False
    enabled: bool = True
    risk_level: RiskLevel = "L0"
    require_approval: bool = False
    scenarios: list[str] = Field(default_factory=list)
    agents: list[str] = Field(default_factory=list)
    status: ConnectionStatus = "untested"
    last_tested_at: str | None = None
    last_error: str | None = None
    calls: int = 0
    created_at: str
    updated_at: str


class ToolConnectionTestResponse(BaseModel):
    """Result of testing a tool connection."""

    ok: bool
    status: ConnectionStatus
    message: str
    tested_at: str


class ToolConnectionAuditEvent(BaseModel):
    """Audit event for tool connection management."""

    id: str
    tool_id: str | None = None
    tool_name: str | None = None
    action: str
    message: str
    created_at: str


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _redis_url() -> str:
    return os.environ.get(
        "AGENTSCOPE_TOOL_CONNECTION_REDIS_URL",
        os.environ.get("REDIS_URL", "redis://localhost:6379/0"),
    )


async def _redis() -> redis.Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.from_url(_redis_url(), decode_responses=True)
    return _redis_client


def _ids_key(user_id: str) -> str:
    return f"agentscope:tool-connections:{user_id}:ids"


def _record_key(user_id: str, tool_id: str) -> str:
    return f"agentscope:tool-connections:{user_id}:record:{tool_id}"


def _audit_key(user_id: str) -> str:
    return f"agentscope:tool-connections:{user_id}:audit"


def _public_record(record: dict[str, Any]) -> ToolConnection:
    secret = record.pop("secret", None)
    record["secret_set"] = bool(secret or record.get("secret_set"))
    return ToolConnection(**record)


def _dump(record: dict[str, Any]) -> str:
    return json.dumps(record, ensure_ascii=False)


async def _append_audit(
    user_id: str,
    action: str,
    message: str,
    tool_id: str | None = None,
    tool_name: str | None = None,
) -> None:
    client = await _redis()
    event = ToolConnectionAuditEvent(
        id=uuid4().hex,
        tool_id=tool_id,
        tool_name=tool_name,
        action=action,
        message=message,
        created_at=_now(),
    )
    await client.lpush(_audit_key(user_id), event.model_dump_json())
    await client.ltrim(_audit_key(user_id), 0, 99)


def _seed_records() -> list[dict[str, Any]]:
    now = _now()
    base = {
        "endpoint": None,
        "host": None,
        "port": None,
        "username": None,
        "auth_type": "none",
        "secret": None,
        "enabled": True,
        "status": "untested",
        "last_tested_at": None,
        "last_error": None,
        "calls": 0,
        "created_at": now,
        "updated_at": now,
    }
    return [
        {
            **base,
            "id": uuid4().hex,
            "name": "SSH 只读诊断",
            "type": "ssh",
            "description": "用于主机在线、端口、基础诊断类只读检查",
            "host": "10.100.30.5",
            "port": 22,
            "username": "root",
            "risk_level": "L1",
            "require_approval": True,
            "scenarios": ["IT 运维助手"],
            "agents": ["工具建议 Agent", "风险评估 Agent"],
        },
        {
            **base,
            "id": uuid4().hex,
            "name": "监控查询",
            "type": "monitor",
            "description": "Prometheus、Zabbix 或其他监控系统 HTTP API",
            "risk_level": "L0",
            "require_approval": False,
            "scenarios": ["IT 运维助手"],
            "agents": ["专业分析 Agent"],
        },
        {
            **base,
            "id": uuid4().hex,
            "name": "日志检索",
            "type": "log",
            "description": "ELK、Loki 或日志平台检索接口",
            "risk_level": "L0",
            "require_approval": False,
            "scenarios": ["IT 运维助手"],
            "agents": ["专业分析 Agent"],
        },
        {
            **base,
            "id": uuid4().hex,
            "name": "工单系统",
            "type": "itsm",
            "description": "创建工单、更新处理结论、同步审批状态",
            "risk_level": "L1",
            "require_approval": True,
            "scenarios": ["IT 运维助手"],
            "agents": ["报告 Agent"],
        },
        {
            **base,
            "id": uuid4().hex,
            "name": "文档解析 / OCR",
            "type": "document_parser",
            "description": "合同、SOP、截图、日志文件解析",
            "risk_level": "L0",
            "require_approval": False,
            "scenarios": ["IT 运维助手", "合同法务初审"],
            "agents": ["知识库 Agent", "专业分析 Agent"],
        },
    ]


async def _ensure_seeded(user_id: str) -> None:
    client = await _redis()
    if await client.scard(_ids_key(user_id)):
        return
    for record in _seed_records():
        await client.sadd(_ids_key(user_id), record["id"])
        await client.set(_record_key(user_id, record["id"]), _dump(record))
    await _append_audit(
        user_id,
        "seed",
        "已初始化 MVP 工具连接模板",
    )


async def _get_record(user_id: str, tool_id: str) -> dict[str, Any]:
    client = await _redis()
    raw = await client.get(_record_key(user_id, tool_id))
    if raw is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tool connection {tool_id!r} not found.",
        )
    return json.loads(raw)


async def _save_record(user_id: str, record: dict[str, Any]) -> None:
    client = await _redis()
    await client.sadd(_ids_key(user_id), record["id"])
    await client.set(_record_key(user_id, record["id"]), _dump(record))


def _derive_host_port(record: dict[str, Any]) -> tuple[str | None, int | None]:
    host = record.get("host")
    port = record.get("port")
    endpoint = record.get("endpoint")
    if (host and port) or not endpoint:
        return host, port

    parsed = urlparse(endpoint)
    if parsed.hostname:
        default_port = 22 if parsed.scheme == "ssh" else None
        return parsed.hostname, parsed.port or default_port
    if ":" in endpoint:
        maybe_host, maybe_port = endpoint.rsplit(":", 1)
        if maybe_port.isdigit():
            return maybe_host, int(maybe_port)
    return host, port


async def _test_tcp(host: str, port: int) -> str:
    async def connect() -> None:
        reader, writer = await asyncio.open_connection(host, port)
        writer.close()
        await writer.wait_closed()

    try:
        await asyncio.wait_for(connect(), timeout=5)
    except (OSError, asyncio.TimeoutError, socket.gaierror) as exc:
        raise RuntimeError(f"无法连接 {host}:{port}：{exc}") from exc
    return f"{host}:{port} 可连接"


def _ssh_key_path_for_record(record: dict[str, Any]) -> str | None:
    if record.get("auth_type") != "ssh_key":
        return None
    secret = (record.get("secret") or "").strip()
    if not secret:
        return None
    if secret.startswith("/") and os.path.exists(secret):
        return secret
    if "BEGIN" not in secret:
        return None

    key_dir = "/opt/agentscope-data/tool_connection_ssh_keys"
    os.makedirs(key_dir, exist_ok=True)
    key_file = os.path.join(key_dir, f"{record.get('id')}.key")
    with open(key_file, "w", encoding="utf-8") as file:
        file.write(secret.replace("\\n", "\n"))
    os.chmod(key_file, 0o600)
    return key_file


async def _test_ssh_login(record: dict[str, Any], host: str, port: int) -> str:
    username = (record.get("username") or "root").strip()
    auth_type = record.get("auth_type") or "none"
    secret = record.get("secret") or ""
    ssh_base = [
        "ssh",
        "-o",
        "StrictHostKeyChecking=no",
        "-o",
        "ConnectTimeout=6",
        "-p",
        str(port),
    ]
    env = None

    if auth_type == "password":
        if not secret:
            raise RuntimeError("密码认证需要填写密码")
        if not shutil.which("sshpass"):
            raise RuntimeError("服务器缺少 sshpass，无法测试密码登录")
        cmd = [
            "sshpass",
            "-e",
            *ssh_base,
            "-o",
            "PreferredAuthentications=password",
            "-o",
            "PubkeyAuthentication=no",
            f"{username}@{host}",
            "true",
        ]
        env = {**os.environ, "SSHPASS": secret}
    else:
        cmd = [
            *ssh_base,
            "-o",
            "BatchMode=yes",
        ]
        key_path = _ssh_key_path_for_record(record)
        if auth_type == "ssh_key":
            if not key_path:
                raise RuntimeError("SSH Key 认证需要填写可用私钥路径或私钥内容")
            cmd += ["-i", key_path]
        cmd += [f"{username}@{host}", "true"]

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=env,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=12)
    except asyncio.TimeoutError as exc:
        proc.kill()
        raise RuntimeError("SSH 登录测试超时") from exc

    if proc.returncode != 0:
        detail = stderr.decode("utf-8", errors="replace").strip()
        if not detail:
            detail = stdout.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"SSH 登录失败：{detail or f'exit {proc.returncode}'}")
    return f"SSH 登录成功：{username}@{host}:{port}"


def _http_probe(endpoint: str, secret: str | None) -> str:
    headers = {"User-Agent": "AgentScope-ToolConnection/1.0"}
    if secret:
        headers["Authorization"] = f"Bearer {secret}"
    req = UrlRequest(endpoint, headers=headers, method="GET")
    with urlopen(req, timeout=5) as res:
        return f"HTTP {res.status}"


async def _test_connection(record: dict[str, Any]) -> str:
    tool_type = record.get("type")
    if tool_type == "document_parser":
        from ...rag import TextParser

        TextParser()
        return "本地文档解析器可用"

    if tool_type == "ssh":
        host, port = _derive_host_port(record)
        if not host or not port:
            raise RuntimeError("SSH 工具需要配置 host/port 或 ssh:// 地址")
        return await _test_ssh_login(record, host, port)

    endpoint = record.get("endpoint")
    if endpoint and endpoint.startswith(("http://", "https://")):
        return await asyncio.to_thread(
            _http_probe,
            endpoint,
            record.get("secret"),
        )
    if endpoint:
        parsed = urlparse(endpoint)
        if parsed.hostname and parsed.port:
            return await _test_tcp(parsed.hostname, parsed.port)
    raise RuntimeError("请先配置可测试的 HTTP 地址或 host/port")


@tool_connection_router.get("/")
async def list_tool_connections(
    user_id: str = Depends(get_current_user_id),
) -> list[ToolConnection]:
    """List all tool connections for the current user."""
    await _ensure_seeded(user_id)
    client = await _redis()
    ids = await client.smembers(_ids_key(user_id))
    records: list[ToolConnection] = []
    for tool_id in ids:
        raw = await client.get(_record_key(user_id, tool_id))
        if raw:
            records.append(_public_record(json.loads(raw)))
    return sorted(records, key=lambda item: item.created_at)


@tool_connection_router.post(
    "/",
    status_code=status.HTTP_201_CREATED,
)
async def create_tool_connection(
    body: ToolConnectionCreate,
    user_id: str = Depends(get_current_user_id),
) -> ToolConnection:
    """Create a new tool connection."""
    now = _now()
    record = {
        **body.model_dump(),
        "id": uuid4().hex,
        "status": "untested",
        "last_tested_at": None,
        "last_error": None,
        "calls": 0,
        "created_at": now,
        "updated_at": now,
    }
    await _save_record(user_id, record)
    await _append_audit(
        user_id,
        "create",
        f"新增工具连接：{record['name']}",
        record["id"],
        record["name"],
    )
    return _public_record(record.copy())


@tool_connection_router.patch("/{tool_id}")
async def update_tool_connection(
    tool_id: str,
    body: ToolConnectionUpdate,
    user_id: str = Depends(get_current_user_id),
) -> ToolConnection:
    """Update an existing tool connection."""
    record = await _get_record(user_id, tool_id)
    patch = body.model_dump(exclude_unset=True)
    if patch.get("secret") == "":
        patch.pop("secret")
    record.update(patch)
    record["updated_at"] = _now()
    await _save_record(user_id, record)
    await _append_audit(
        user_id,
        "update",
        f"更新工具连接：{record['name']}",
        record["id"],
        record["name"],
    )
    return _public_record(record.copy())


@tool_connection_router.delete(
    "/{tool_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_tool_connection(
    tool_id: str,
    user_id: str = Depends(get_current_user_id),
) -> None:
    """Delete a tool connection."""
    record = await _get_record(user_id, tool_id)
    client = await _redis()
    await client.delete(_record_key(user_id, tool_id))
    await client.srem(_ids_key(user_id), tool_id)
    await _append_audit(
        user_id,
        "delete",
        f"删除工具连接：{record['name']}",
        tool_id,
        record["name"],
    )


@tool_connection_router.post("/{tool_id}/test")
async def test_tool_connection(
    tool_id: str,
    user_id: str = Depends(get_current_user_id),
) -> ToolConnectionTestResponse:
    """Test a tool connection and persist the health state."""
    record = await _get_record(user_id, tool_id)
    tested_at = _now()
    try:
        message = await _test_connection(record)
        ok = True
        conn_status: ConnectionStatus = "healthy"
        record["last_error"] = None
    except Exception as exc:
        message = str(exc)
        ok = False
        conn_status = "failed"
        record["last_error"] = message

    record["status"] = conn_status
    record["last_tested_at"] = tested_at
    record["updated_at"] = tested_at
    await _save_record(user_id, record)
    await _append_audit(
        user_id,
        "test",
        f"{record['name']} 测试{'成功' if ok else '失败'}：{message}",
        record["id"],
        record["name"],
    )
    return ToolConnectionTestResponse(
        ok=ok,
        status=conn_status,
        message=message,
        tested_at=tested_at,
    )


@tool_connection_router.get("/audit")
async def list_tool_connection_audit(
    user_id: str = Depends(get_current_user_id),
) -> list[ToolConnectionAuditEvent]:
    """Return recent tool connection audit events."""
    client = await _redis()
    raw_events = await client.lrange(_audit_key(user_id), 0, 49)
    return [ToolConnectionAuditEvent(**json.loads(item)) for item in raw_events]
