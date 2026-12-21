import { fetchFederationCapital } from './realm-gos-client.js';

self.onmessage = async ({ data: { id, canisterId } }) => {
	self.postMessage({ id, capital: await fetchFederationCapital(canisterId) });
};
