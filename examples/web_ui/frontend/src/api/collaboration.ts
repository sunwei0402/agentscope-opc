import { client } from './client';

export type CollaborationStatus = 'waiting' | 'running' | 'done' | 'failed' | 'idle';
export type CollaborationStepStatus = 'waiting' | 'running' | 'done' | 'failed';

export interface CollaborationAgent {
	name: string;
	role: string;
	status: CollaborationStatus;
	current_action: string;
	description: string;
	evidence_count: number;
}

export interface CollaborationStep {
	id: string;
	agent: string;
	title: string;
	status: CollaborationStepStatus;
	detail: string;
	tool: string | null;
}

export interface CollaborationArtifact {
	title: string;
	type: string;
	content: string;
	status: CollaborationStepStatus;
}

export interface CollaborationState {
	task_title: string;
	status: CollaborationStatus;
	summary: string;
	agents: CollaborationAgent[];
	steps: CollaborationStep[];
	artifacts: CollaborationArtifact[];
	is_running: boolean;
	message_count: number;
}

export const collaborationApi = {
	getSession: (sessionId: string, agentId: string) =>
		client.get<CollaborationState>(`/collaboration/session/${sessionId}`, {
			agent_id: agentId,
		}),
};
