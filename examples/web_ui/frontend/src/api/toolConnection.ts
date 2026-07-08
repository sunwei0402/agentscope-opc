import { client } from './client';

export type ToolConnectionType =
	| 'ssh'
	| 'monitor'
	| 'log'
	| 'itsm'
	| 'document_parser'
	| 'custom_api';

export type ToolConnectionRisk = 'L0' | 'L1' | 'L2' | 'L3';
export type ToolConnectionStatus = 'untested' | 'healthy' | 'failed';

export interface ToolConnection {
	id: string;
	name: string;
	type: ToolConnectionType;
	description: string;
	endpoint: string | null;
	host: string | null;
	port: number | null;
	username: string | null;
	auth_type: string;
	secret_set: boolean;
	enabled: boolean;
	risk_level: ToolConnectionRisk;
	require_approval: boolean;
	scenarios: string[];
	agents: string[];
	status: ToolConnectionStatus;
	last_tested_at: string | null;
	last_error: string | null;
	calls: number;
	created_at: string;
	updated_at: string;
}

export interface ToolConnectionInput {
	name: string;
	type: ToolConnectionType;
	description: string;
	endpoint?: string | null;
	host?: string | null;
	port?: number | null;
	username?: string | null;
	auth_type: string;
	secret?: string | null;
	enabled: boolean;
	risk_level: ToolConnectionRisk;
	require_approval: boolean;
	scenarios: string[];
	agents: string[];
}

export interface ToolConnectionAuditEvent {
	id: string;
	tool_id: string | null;
	tool_name: string | null;
	action: string;
	message: string;
	created_at: string;
}

export interface ToolConnectionTestResponse {
	ok: boolean;
	status: ToolConnectionStatus;
	message: string;
	tested_at: string;
}

export const toolConnectionApi = {
	list: () => client.get<ToolConnection[]>('/tool-connections/'),
	create: (body: ToolConnectionInput) => client.post<ToolConnection>('/tool-connections/', body),
	update: (id: string, body: Partial<ToolConnectionInput>) =>
		client.patch<ToolConnection>(`/tool-connections/${id}`, body),
	remove: (id: string) => client.delete(`/tool-connections/${id}`),
	test: (id: string) =>
		client.post<ToolConnectionTestResponse>(`/tool-connections/${id}/test`),
	audit: () => client.get<ToolConnectionAuditEvent[]>('/tool-connections/audit'),
};
