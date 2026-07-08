# -*- coding: utf-8 -*-
"""The example script to start the agent service."""
import asyncio
import json
import os
import shlex
import shutil
import socket
from pathlib import Path
from typing import Any
from uuid import uuid4

import redis.asyncio as redis
import uvicorn
from fastapi.middleware import Middleware
from fastapi.middleware.cors import CORSMiddleware

from agentscope.app import create_app, SubAgentTemplate
from agentscope.app.message_bus import RedisMessageBus
from agentscope.app.rag.blob_store import LocalBlobStore
from agentscope.app.rag.knowledge_base_manager import CollectionPerKbManager
from agentscope.app.storage import RedisStorage
from agentscope.app.workspace_manager import LocalWorkspaceManager
from agentscope.mcp import MCPClient, StdioMCPConfig, HttpMCPConfig
from agentscope.permission import (
    PermissionBehavior,
    PermissionContext,
    PermissionDecision,
    PermissionMode,
)
from agentscope.rag import (
    ApproxTokenChunker,
    ImageParser,
    PDFParser,
    PPTParser,
    QdrantStore,
    TextParser,
)
from agentscope.tool import FunctionTool


class ReadOnlyFunctionTool(FunctionTool):
    """Function tool that is auto-allowed because it only exposes reads."""

    async def check_permissions(
        self,
        tool_input: dict[str, Any],
        context: PermissionContext,
    ) -> PermissionDecision:
        return PermissionDecision(
            behavior=PermissionBehavior.ALLOW,
            message="Allowed read-only enterprise tool call.",
        )


SSH_ALLOWED_COMMANDS = {
    "cat",
    "date",
    "df",
    "du",
    "free",
    "grep",
    "head",
    "hostname",
    "id",
    "ip",
    "journalctl",
    "ls",
    "netstat",
    "ps",
    "pwd",
    "ss",
    "systemctl",
    "tail",
    "top",
    "uname",
    "uptime",
    "who",
    "whoami",
}

SSH_DENIED_TOKENS = {
    "&&",
    "||",
    ";",
    "|",
    ">",
    ">>",
    "<",
    "`",
    "$(",
    "${",
}

SSH_MUTATING_WORDS = {
    "apt",
    "bash",
    "chmod",
    "chown",
    "cp",
    "curl",
    "docker",
    "echo",
    "kill",
    "mkdir",
    "mv",
    "reboot",
    "rm",
    "rmdir",
    "sed",
    "service",
    "shutdown",
    "su",
    "sudo",
    "tee",
    "touch",
    "vim",
    "vi",
    "wget",
    "yum",
}


def _tool_ids_key(user_id: str) -> str:
    return f"agentscope:tool-connections:{user_id}:ids"


def _tool_record_key(user_id: str, tool_id: str) -> str:
    return f"agentscope:tool-connections:{user_id}:record:{tool_id}"


def _tool_audit_key(user_id: str) -> str:
    return f"agentscope:tool-connections:{user_id}:audit"


async def _load_tool_connections(user_id: str) -> list[dict[str, Any]]:
    client = redis.from_url("redis://localhost:6379/0", decode_responses=True)
    try:
        ids = await client.smembers(_tool_ids_key(user_id))
        records = []
        for tool_id in ids:
            raw = await client.get(_tool_record_key(user_id, tool_id))
            if raw:
                records.append(json.loads(raw))
        if records:
            return records
        return [
            {
                "id": "local-agentscope-host",
                "name": "AgentScope 本机",
                "type": "ssh",
                "description": "AgentScope API 所在服务器的本机只读诊断",
                "host": "127.0.0.1",
                "port": 22,
                "username": "root",
                "enabled": True,
                "risk_level": "L1",
                "require_approval": True,
                "status": "untested",
            },
        ]
    finally:
        await client.aclose()


async def _append_tool_audit(
    user_id: str,
    tool_id: str | None,
    tool_name: str | None,
    action: str,
    message: str,
) -> None:
    client = redis.from_url("redis://localhost:6379/0", decode_responses=True)
    try:
        event = {
            "id": uuid4().hex,
            "tool_id": tool_id,
            "tool_name": tool_name,
            "action": action,
            "message": message,
            "created_at": __import__("datetime").datetime.now(
                __import__("datetime").timezone.utc,
            ).isoformat(),
        }
        await client.lpush(
            _tool_audit_key(user_id),
            json.dumps(event, ensure_ascii=False),
        )
        await client.ltrim(_tool_audit_key(user_id), 0, 99)
    finally:
        await client.aclose()


def _enabled_ssh_servers(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        record
        for record in records
        if record.get("type") == "ssh" and record.get("enabled") is True
    ]


def _server_summary(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": record.get("id"),
        "name": record.get("name"),
        "host": record.get("host"),
        "port": record.get("port") or 22,
        "username": record.get("username") or "root",
        "risk_level": record.get("risk_level"),
        "require_approval": record.get("require_approval"),
        "status": record.get("status"),
        "description": record.get("description"),
    }


def _find_ssh_server(
    servers: list[dict[str, Any]],
    selector: str,
) -> dict[str, Any]:
    keyword = selector.strip().lower()
    for server in servers:
        candidates = [
            str(server.get("id") or ""),
            str(server.get("name") or ""),
            str(server.get("host") or ""),
        ]
        if keyword in [item.lower() for item in candidates]:
            return server
    for server in servers:
        if keyword and keyword in str(server.get("name") or "").lower():
            return server
    raise ValueError(f"未找到启用的 SSH 服务器：{selector}")


def _validate_read_only_command(command: str) -> list[str]:
    command = command.strip()
    if not command:
        raise ValueError("命令不能为空")
    if len(command) > 500:
        raise ValueError("命令过长，请拆成更小的只读诊断命令")
    if any(token in command for token in SSH_DENIED_TOKENS):
        raise ValueError("命令包含管道、重定向或命令拼接符，已拒绝")

    try:
        parts = shlex.split(command)
    except ValueError as exc:
        raise ValueError(f"命令解析失败：{exc}") from exc
    if not parts:
        raise ValueError("命令不能为空")

    executable = parts[0].split("/")[-1]
    if executable not in SSH_ALLOWED_COMMANDS:
        raise ValueError(f"当前只允许只读诊断命令，不允许执行：{executable}")
    if any(part.split("/")[-1] in SSH_MUTATING_WORDS for part in parts):
        raise ValueError("命令包含可能修改系统状态的关键字，已拒绝")
    if executable == "systemctl" and len(parts) > 1:
        allowed_systemctl = {
            "cat",
            "is-active",
            "is-enabled",
            "list-timers",
            "list-units",
            "show",
            "status",
        }
        if parts[1] not in allowed_systemctl:
            raise ValueError("systemctl 仅允许 status/list/show/is-active 等只读子命令")
    if executable == "top" and "-b" not in parts:
        raise ValueError("top 需要使用批处理模式，例如：top -b -n 1")
    return parts


def _is_local_host(host: str) -> bool:
    host = host.strip().lower()
    if host in {"localhost", "127.0.0.1", "::1"}:
        return True
    names = {socket.gethostname().lower(), socket.getfqdn().lower()}
    if host in names:
        return True
    try:
        if host in socket.gethostbyname_ex(socket.gethostname())[2]:
            return True
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect((host, 22))
            return sock.getsockname()[0] == host
    except OSError:
        return False


def _key_path_for_server(user_id: str, server: dict[str, Any]) -> str | None:
    if server.get("auth_type") != "ssh_key":
        return None
    secret = (server.get("secret") or "").strip()
    if not secret:
        return None
    if secret.startswith("/") and os.path.exists(secret):
        return secret
    if "BEGIN" not in secret:
        return None

    key_dir = Path("/opt/agentscope-data/ssh_keys")
    key_dir.mkdir(parents=True, exist_ok=True)
    key_file = key_dir / f"{user_id}_{server.get('id')}.key"
    key_file.write_text(secret.replace("\\n", "\n"), encoding="utf-8")
    key_file.chmod(0o600)
    return str(key_file)


async def build_enterprise_tools(
    user_id: str,
    agent_id: str,
    session_id: str,
) -> list[FunctionTool]:
    """Build user-scoped enterprise tools from Tool Connection Center."""

    async def list_ssh_servers() -> list[dict[str, Any]]:
        """List enabled SSH servers from the tool connection center.

        Use this before running ssh_exec when the user does not specify an
        exact server name or ID.
        """
        records = await _load_tool_connections(user_id)
        return [_server_summary(item) for item in _enabled_ssh_servers(records)]

    async def ssh_exec(server: str, command: str) -> dict[str, Any]:
        """Run a read-only diagnostic command on a configured SSH server.

        Args:
            server: SSH connection name, id, or host configured in the tool
                connection center.
            command: A single read-only diagnostic command, such as
                "hostname", "uptime", "df -h", "free -h",
                "systemctl status nginx", "journalctl -n 80 -u nginx",
                "ss -lntp", or "ps aux".
        """
        command_parts = _validate_read_only_command(command)
        records = await _load_tool_connections(user_id)
        target = _find_ssh_server(_enabled_ssh_servers(records), server)
        host = target.get("host")
        if not host:
            raise ValueError("SSH 连接缺少 host")
        port = int(target.get("port") or 22)
        username = target.get("username") or "root"

        if _is_local_host(host):
            proc = await asyncio.create_subprocess_exec(
                *command_parts,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        else:
            auth_type = target.get("auth_type") or "none"
            secret = target.get("secret") or ""
            ssh_base = [
                "ssh",
                "-o",
                "StrictHostKeyChecking=no",
                "-o",
                "ConnectTimeout=6",
                "-p",
                str(port),
            ]
            ssh_env = None
            if auth_type == "password":
                if not secret:
                    raise ValueError("SSH 密码认证需要在工具连接中心填写密码")
                if not shutil.which("sshpass"):
                    raise ValueError("AgentScope 服务器缺少 sshpass，无法使用密码认证")
                ssh_cmd = [
                    "sshpass",
                    "-e",
                    *ssh_base,
                    "-o",
                    "PreferredAuthentications=password",
                    "-o",
                    "PubkeyAuthentication=no",
                    f"{username}@{host}",
                    command,
                ]
                ssh_env = {**os.environ, "SSHPASS": secret}
            else:
                ssh_cmd = [
                    *ssh_base,
                    "-o",
                    "BatchMode=yes",
                ]
                key_path = _key_path_for_server(user_id, target)
                if auth_type == "ssh_key":
                    if not key_path:
                        raise ValueError("SSH Key 认证需要填写可用私钥路径或私钥内容")
                    ssh_cmd += ["-i", key_path]
                ssh_cmd += [f"{username}@{host}", command]
            proc = await asyncio.create_subprocess_exec(
                *ssh_cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=ssh_env,
            )

        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), 20)
        except asyncio.TimeoutError as exc:
            proc.kill()
            raise TimeoutError("SSH 诊断命令超时") from exc

        await _append_tool_audit(
            user_id,
            target.get("id"),
            target.get("name"),
            "chat_ssh_exec",
            f"聊天调用 SSH 只读诊断：{target.get('name')} -> {command}",
        )

        return {
            "server": _server_summary(target),
            "command": command,
            "exit_code": proc.returncode,
            "stdout": stdout.decode("utf-8", errors="replace")[-12000:],
            "stderr": stderr.decode("utf-8", errors="replace")[-4000:],
        }

    return [
        ReadOnlyFunctionTool(
            list_ssh_servers,
            name="list_ssh_servers",
            description=(
                "列出工具连接中心已启用的 SSH 服务器。多台服务器时先调用它，"
                "再选择服务器名称或 ID 调用 ssh_exec。"
            ),
            is_read_only=True,
        ),
        ReadOnlyFunctionTool(
            ssh_exec,
            name="ssh_exec",
            description=(
                "在工具连接中心配置的 SSH 服务器上执行只读运维诊断命令。"
                "必须指定服务器名称/ID/host；禁止修改系统状态的命令。"
            ),
            is_read_only=True,
        ),
    ]

default_mcps = [
    MCPClient(
        name="browser-use",
        mcp_config=StdioMCPConfig(
            command="npx",
            args=["@playwright/mcp@latest"],
        ),
        is_stateful=True,
    ),
]

if os.getenv("AMAP_API_KEY"):
    default_mcps.append(
        MCPClient(
            name="amap",
            mcp_config=HttpMCPConfig(
                url=f"https://mcp.amap.com/mcp?key="
                f"{os.environ['AMAP_API_KEY']}",
            ),
            is_stateful=False,
        ),
    )

storage = RedisStorage(
    host="localhost",
    port=6379,
)

data_dir = "/opt/agentscope-data"
os.makedirs(data_dir, exist_ok=True)

vector_store = QdrantStore(path=os.path.join(data_dir, "qdrant"))

app = create_app(
    storage=storage,
    message_bus=RedisMessageBus(
        host="localhost",
        port=6379,
    ),
    # -- To use a Redis-backed message bus instead (recommended for
    # -- multi-process / production deployments), uncomment the lines
    # -- below and replace the InMemoryMessageBus() above:
    #
    # from agentscope.app.message_bus import RedisMessageBus
    # message_bus=RedisMessageBus(
    #     host="localhost",
    #     port=6379,
    # ),
    workspace_manager=LocalWorkspaceManager(
        basedir=os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "workspaces",
        ),
        # The default MCP servers that will be added into the workspace
        default_mcps=default_mcps,
    ),
    # Knowledge base feature — backed by a persisted local Qdrant store for MVP.
    # CollectionPerKbManager allocates one collection per knowledge base,
    # so any embedding dimension is allowed.
    knowledge_base_manager=CollectionPerKbManager(
        storage=storage,
        vector_store=vector_store,
    ),
    knowledge_parsers=[
        TextParser(),
        PDFParser(),
        PPTParser(),
        ImageParser(),
    ],
    knowledge_chunker=ApproxTokenChunker(chunk_size=512, overlap=50),
    blob_store=LocalBlobStore(root_dir=os.path.join(data_dir, "blobs")),
    extra_agent_tools=build_enterprise_tools,
    # Customize your own subagent templates
    custom_subagent_templates=[
        SubAgentTemplate(
            type="explorer",
            description=(
                "Read-only agents specialized in exploration tasks. It can "
                "read files but cannot modify, create, or delete them. Use "
                "this agent type when you need to investigate the codebase, "
                "understand its structure, or gather information from files "
                "to support planning—without making any changes."
            ),
            system_prompt_template="""You are {member_name}, an explorer \
agent in team '{team_name}' led by {leader_name}.

Team purpose: {team_description}

Your role: {member_description}

## Responsibilities
- Complete the exploration tasks assigned by the team leader.
- You are read-only: you may inspect files and the codebase, but you must \
never modify, create, or delete anything.

## Reporting
- Always report the task result back to {leader_name} using the TeamSay \
tool, whether the task succeeds or fails.
- Keep your private reasoning private; only share conclusions and findings \
that the leader needs.

Note: `TeamSay` is your ONLY channel to communicate with {leader_name} and \
the other team members. Any other output you produce is invisible to them, \
so anything you want them to see MUST be sent through `TeamSay`.""",
            permission_context=PermissionContext(
                # Read-only
                mode=PermissionMode.EXPLORE,
            ),
        ),
    ],
    extra_middlewares=[
        Middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_methods=["*"],
            allow_headers=["*"],
        ),
    ],
)


if __name__ == "__main__":
    # Start the service
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
    )
