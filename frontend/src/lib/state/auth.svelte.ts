import { ApiError, apiRequest } from '#lib/api/client.ts';
import type { Player } from '#lib/types.ts';

interface AuthMePayload {
	email: string;
	auth_required: boolean;
	is_admin?: boolean;
	pending_access_requests?: number;
}

class AuthState {
	checked = $state(false);
	required = $state(false);
	authenticated = $state(false);
	isAdmin = $state(false);
	pendingAccessRequests = $state(0);
	adminDialogOpen = $state(false);
	googleClientId = $state('');
	error = $state('');
	player = $state<Player | null>(null);

	private applyMe(me: AuthMePayload) {
		this.isAdmin = Boolean(me.is_admin);
		this.pendingAccessRequests = me.pending_access_requests ?? 0;
	}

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
				try {
					const me = await apiRequest<AuthMePayload>('/auth/me');
					this.applyMe(me);
				} catch {
					this.isAdmin = true;
					this.pendingAccessRequests = 0;
				}
				await this.fetchPlayer();
				return;
			}

			try {
				const me = await apiRequest<AuthMePayload>('/auth/me');
				this.applyMe(me);
				this.authenticated = true;
				await this.fetchPlayer();
			} catch (err) {
				this.authenticated = false;
				this.isAdmin = false;
				this.pendingAccessRequests = 0;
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
				this.isAdmin = false;
				this.pendingAccessRequests = 0;
				if (err.status === 403) {
					this.error = err.detail || 'Your account is not authorized.';
				}
			} else {
				console.error('Failed to fetch player profile:', err);
			}
		}
	}

	async onAuthenticated(me?: AuthMePayload) {
		this.error = '';
		this.authenticated = true;
		if (me) {
			this.applyMe(me);
		} else {
			try {
				const fetched = await apiRequest<AuthMePayload>('/auth/me');
				this.applyMe(fetched);
			} catch {
				// ignore; fetchPlayer will still validate session
			}
		}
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
			this.isAdmin = false;
			this.pendingAccessRequests = 0;
			this.adminDialogOpen = false;
			if (typeof window !== 'undefined') {
				window.location.href = '/';
			}
		}
	}
}

export const authState = new AuthState();
