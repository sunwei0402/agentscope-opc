import { client } from './client';
import type { ListModelResponse, ListTTSModelResponse } from './types';

export const modelApi = {
	list: (provider: string, credentialId?: string) =>
		client.get<ListModelResponse>(
			'/model/',
			credentialId ? { provider, credential_id: credentialId } : { provider },
		),
};

export const ttsModelApi = {
	list: (provider: string) => client.get<ListTTSModelResponse>('/tts-model/', { provider }),
};
