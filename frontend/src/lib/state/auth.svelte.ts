import {
	ApiError,
	apiRequest,
	formatClientError,
	setAuthInvalidatedHandler
} from '#lib/api/client.ts';
import type { AuthMePayload, Player } from '#lib/types.ts';

type ResetHandler = () => void;

class AuthState {
	checked = $state(false);
	configLoaded = $state(false);
	required = $state(false);
	authenticated = $state(false);
	isAdmin = $state(false);
	pendingAccessRequests = $state(0);
	adminDialogOpen = $state(false);
	googleClientId = $state('');
	error = $state('');
	initError = $state('');
	logoutError = $state('');
	player = $state<Player | null>(null);
	playerLoading = $state(false);
	playerError = $state('');

	private resetHandlers = new Set<ResetHandler>();

	constructor() {
		setAuthInvalidatedHandler((status, detail) => {
			this.clearSessionState(
				status === 403 ? detail || 'Your account is not authorized.' : ''
			);
		});
	}

	registerResetHandler(handler: ResetHandler) {
		this.resetHandlers.add(handler);
	}

	private resetUserStores() {
		for (const handler of this.resetHandlers) {
			try {
				handler();
			} catch {
				// isolate store resets
			}
		}
	}

	private clearSessionState(errorMessage = '') {
		this.player = null;
		this.playerError = '';
		this.playerLoading = false;
		this.authenticated = false;
		this.isAdmin = false;
		this.pendingAccessRequests = 0;
		this.adminDialogOpen = false;
		this.error = errorMessage;
		this.resetUserStores();
	}

	private applyMe(me: AuthMePayload) {
		this.isAdmin = Boolean(me.is_admin);
		this.pendingAccessRequests = me.pending_access_requests ?? 0;
	}

	async init() {
		this.checked = false;
		this.configLoaded = false;
		this.error = '';
		this.initError = '';
		this.logoutError = '';
		try {
			const cfg = await apiRequest<{ auth_required: boolean; google_client_id: string }>(
				'/auth/config',
				{ skipAuthNotify: true }
			);
			this.required = cfg.auth_required;
			this.googleClientId = cfg.google_client_id || '';
			this.configLoaded = true;

			if (!cfg.auth_required) {
				this.authenticated = true;
				try {
					const me = await apiRequest<AuthMePayload>('/auth/me', { skipAuthNotify: true });
					this.applyMe(me);
				} catch {
					// Fail closed on admin UI if /auth/me fails
					this.isAdmin = false;
					this.pendingAccessRequests = 0;
				}
				await this.fetchPlayer();
				return;
			}

			try {
				const me = await apiRequest<AuthMePayload>('/auth/me', { skipAuthNotify: true });
				this.applyMe(me);
				this.authenticated = true;
				await this.fetchPlayer();
			} catch (err) {
				if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
					this.clearSessionState(
						err.status === 403 ? err.detail || 'Your account is not authorized.' : ''
					);
				} else {
					this.clearSessionState();
					this.initError = formatClientError(
						err,
						'Unable to reach the Connections server. Please try again.'
					);
				}
			}
		} catch (err) {
			console.error('Failed to initialize authentication:', err);
			this.clearSessionState();
			this.initError = formatClientError(
				err,
				'Unable to reach the Connections server. Please try again.'
			);
		} finally {
			this.checked = true;
		}
	}

	async fetchPlayer(): Promise<boolean> {
		this.playerLoading = true;
		this.playerError = '';
		try {
			this.player = await apiRequest<Player>('/player/current');
			return true;
		} catch (err) {
			if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
				this.clearSessionState(
					err.status === 403 ? err.detail || 'Your account is not authorized.' : ''
				);
			} else {
				this.playerError = formatClientError(err, 'Failed to load player profile.');
				console.error('Failed to fetch player profile:', err);
			}
			return false;
		} finally {
			this.playerLoading = false;
		}
	}

	async onAuthenticated(me?: AuthMePayload) {
		this.error = '';
		this.initError = '';
		this.logoutError = '';
		this.resetUserStores();
		if (me) {
			this.applyMe(me);
		} else {
			try {
				const fetched = await apiRequest<AuthMePayload>('/auth/me', {
					skipAuthNotify: true
				});
				this.applyMe(fetched);
			} catch {
				// fetchPlayer will verify session below
			}
		}
		const ok = await this.fetchPlayer();
		if (ok || !this.error) {
			this.authenticated = true;
		}
	}

	async logout(): Promise<boolean> {
		this.logoutError = '';
		try {
			await apiRequest('/auth/logout', { method: 'POST', body: {}, skipAuthNotify: true });
			this.clearSessionState();
			if (typeof window !== 'undefined') {
				window.location.href = '/';
			}
			return true;
		} catch (err) {
			// If session is already gone (401), treat as signed out cleanly
			if (err instanceof ApiError && err.status === 401) {
				this.clearSessionState();
				if (typeof window !== 'undefined') {
					window.location.href = '/';
				}
				return true;
			}
			this.logoutError = formatClientError(err, 'Could not sign out. Please try again.');
			console.error('Failed to sign out cleanly:', err);
			return false;
		}
	}
}

export const authState = new AuthState();
