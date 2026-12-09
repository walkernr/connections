import { ApiError, apiRequest } from '#lib/api/client.ts';
import type { Player } from '#lib/types.ts';

class AuthState {
	checked = $state(false);
	required = $state(false);
	authenticated = $state(false);
	googleClientId = $state('');
	error = $state('');
	player = $state<Player | null>(null);

	async init() {
		this.checked = false;
		this.error = '';
		try {
			const cfg = await apiRequest<{ auth_required: boolean; google_client_id: string }>(
				'/auth/config'
			);
			this.required = cfg.auth_required;
			this.googleClientId = cfg.google_client_id || '';

			if (!cfg.auth_required) {
				this.authenticated = true;
				await this.fetchPlayer();
				return;
			}

			try {
				await apiRequest<{ email: string; auth_required: boolean }>('/auth/me');
				this.authenticated = true;
				await this.fetchPlayer();
			} catch (err) {
				this.authenticated = false;
				if (err instanceof ApiError && err.status === 403) {
					this.error = err.detail || 'Your account is not authorized.';
				}
			}
		} catch (err) {
			console.error('Failed to initialize authentication:', err);
			this.error = 'Unable to reach server. Please refresh.';
		} finally {
			this.checked = true;
		}
	}

	async fetchPlayer() {
		try {
			this.player = await apiRequest<Player>('/player/current');
		} catch (err) {
			if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
				this.authenticated = false;
				if (err.status === 403) {
					this.error = err.detail || 'Your account is not authorized.';
				}
			} else {
				console.error('Failed to fetch player profile:', err);
			}
		}
	}

	async onAuthenticated() {
		this.error = '';
		this.authenticated = true;
		await this.fetchPlayer();
	}

	async logout() {
		try {
			await apiRequest('/auth/logout', { method: 'POST', body: {} });
		} catch (err) {
			console.error('Failed to sign out cleanly:', err);
		} finally {
			this.player = null;
			this.authenticated = false;
			if (typeof window !== 'undefined') {
				window.location.href = '/';
			}
		}
	}
}

export const authState = new AuthState();
