<script lang="ts">
	import { ApiError, apiRequest } from '#lib/api/client.ts';
	import BrailleSpinner from '#lib/components/BrailleSpinner.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import { themeState } from '#lib/state/theme.svelte.ts';
	import type { AuthMePayload } from '#lib/types.ts';

	interface UnlistedAccount {
		email: string;
		name: string;
		requestToken: string;
		requestStatus: string | null;
	}

	let {
		googleClientId,
		initialError = '',
		onAuthenticated
	}: {
		googleClientId: string;
		initialError?: string;
		onAuthenticated: (me?: AuthMePayload) => void | Promise<void>;
	} = $props();

	let buttonEl = $state<HTMLDivElement | null>(null);
	let scriptReady = $state(false);
	let submitting = $state(false);
	let requestingAccess = $state(false);
	let error = $state('');
	let infoMessage = $state('');
	let note = $state('');
	let unlistedAccount = $state<UnlistedAccount | null>(null);

	$effect(() => {
		error = initialError;
	});

	$effect(() => {
		if (!googleClientId) {
			if (!initialError) {
				error = 'Google Sign-In is not configured on this server.';
			}
			return;
		}
		if (window.google?.accounts?.id) {
			scriptReady = true;
			return;
		}
		const existing = document.querySelector<HTMLScriptElement>(
			'script[src="https://accounts.google.com/gsi/client"]'
		);
		const onLoad = () => {
			scriptReady = true;
		};
		const onError = () => {
			error = 'Failed to load Google Sign-In. Please refresh and try again.';
		};
		if (existing) {
			existing.addEventListener('load', onLoad);
			existing.addEventListener('error', onError);
			return () => {
				existing.removeEventListener('load', onLoad);
				existing.removeEventListener('error', onError);
			};
		}
		const script = document.createElement('script');
		script.src = 'https://accounts.google.com/gsi/client';
		script.async = true;
		script.defer = true;
		script.onload = onLoad;
		script.onerror = () => {
			script.remove();
			onError();
		};
		document.head.appendChild(script);
		return () => {
			script.onload = null;
			script.onerror = null;
		};
	});

	$effect(() => {
		const mode = themeState.mode;
		const showingLogin = !unlistedAccount;
		if (
			!showingLogin ||
			!scriptReady ||
			!googleClientId ||
			!buttonEl ||
			!window.google?.accounts?.id
		) {
			return;
		}

		const handleCredential = async (response: { credential?: string }) => {
			if (!response.credential) {
				error = 'Google Sign-In did not return a credential.';
				return;
			}
			submitting = true;
			error = '';
			infoMessage = '';
			try {
				const me = await apiRequest<AuthMePayload>('/auth/google', {
					method: 'POST',
					body: { credential: response.credential },
					skipAuthNotify: true
				});
				await onAuthenticated(me);
			} catch (err: unknown) {
				if (
					err instanceof ApiError &&
					err.status === 403 &&
					err.data?.code === 'not_allowlisted' &&
					typeof err.data?.request_token === 'string' &&
					typeof err.data?.email === 'string'
				) {
					unlistedAccount = {
						email: err.data.email,
						name: typeof err.data.name === 'string' ? err.data.name : '',
						requestToken: err.data.request_token,
						requestStatus:
							typeof err.data.request_status === 'string' ? err.data.request_status : null
					};
					note = '';
					error = '';
				} else if (err instanceof ApiError) {
					error = err.detail || 'Sign-in failed.';
				} else {
					error = 'Sign-in failed. Please try again.';
				}
			} finally {
				submitting = false;
			}
		};

		const containerWidth = buttonEl.parentElement?.clientWidth || 280;
		const buttonWidth = Math.max(200, Math.min(280, Math.floor(containerWidth - 8)));

		buttonEl.replaceChildren();
		window.google.accounts.id.initialize({
			client_id: googleClientId,
			callback: handleCredential
		});
		window.google.accounts.id.renderButton(buttonEl, {
			theme: mode === 'dark' ? 'filled_black' : 'outline',
			size: 'large',
			shape: 'pill',
			width: buttonWidth,
			text: 'signin_with'
		});
	});

	async function handleRequestAccess() {
		if (!unlistedAccount || requestingAccess) return;
		requestingAccess = true;
		error = '';
		try {
			const res = await apiRequest<{ status: string; email: string; already_requested: boolean }>(
				'/auth/request-access',
				{
					method: 'POST',
					body: {
						request_token: unlistedAccount.requestToken,
						note: note.trim()
					},
					skipAuthNotify: true
				}
			);
			if (res.status === 'already_approved') {
				unlistedAccount = null;
				error = '';
				infoMessage = 'Your account is already approved! Sign in with Google below to start playing.';
				return;
			}
			unlistedAccount = {
				...unlistedAccount,
				requestStatus: res.status || 'pending'
			};
		} catch (err: unknown) {
			if (err instanceof ApiError) {
				error = err.detail || 'Could not submit access request.';
			} else {
				error = 'Could not submit access request. Please try again.';
			}
		} finally {
			requestingAccess = false;
		}
	}

	function resetToSignIn() {
		unlistedAccount = null;
		note = '';
		error = '';
		infoMessage = '';
	}
</script>

<div class="flex flex-col items-center py-10">
	<div
		class="w-full max-w-md rounded-[28px] border border-outline-variant/50 bg-surface-container-low px-6 py-8 text-center sm:p-9"
	>
		{#if unlistedAccount}
			<div
				class="mx-auto mb-5 flex h-14 w-14 items-center justify-center rounded-full bg-primary-container text-on-primary-container"
			>
				<Icon
					name={unlistedAccount.requestStatus === 'pending' ? 'check' : 'shield'}
					class="h-7 w-7"
				/>
			</div>

			{#if unlistedAccount.requestStatus === 'pending'}
				<h1 class="text-2xl font-bold text-on-surface">Request Pending</h1>
				<p class="mt-2 text-sm text-on-surface-variant">
					Your access request for
					<strong class="text-on-surface">{unlistedAccount.email}</strong>
					has been sent. Once approved, sign in again to start playing.
				</p>

				<div class="mt-6 flex flex-col gap-2.5">
					<button
						type="button"
						onclick={resetToSignIn}
						class="w-full rounded-full bg-primary px-5 py-2.5 text-sm font-bold text-on-primary transition-all hover:brightness-105 cursor-pointer"
					>
						Try Signing In Again
					</button>
				</div>
			{:else if unlistedAccount.requestStatus === 'denied'}
				<h1 class="text-2xl font-bold text-on-surface">Access Not Approved</h1>
				<p class="mt-2 text-sm text-on-surface-variant">
					Access for <strong class="text-on-surface">{unlistedAccount.email}</strong> was not approved.
					Reach out to the host if you think this was a mistake.
				</p>

				<button
					type="button"
					onclick={resetToSignIn}
					class="mt-6 w-full rounded-full border border-outline-variant bg-surface-container-lowest px-5 py-2.5 text-sm font-semibold text-on-surface transition-colors hover:bg-surface-container-high cursor-pointer"
				>
					Use a Different Account
				</button>
			{:else}
				<h1 class="text-2xl font-bold text-on-surface">Request Access</h1>
				<p class="mt-2 text-sm text-on-surface-variant">
					Connections is invite-only. Request access for your verified Google account below.
				</p>

				<div
					class="mt-4 inline-flex max-w-full items-center gap-2 rounded-full bg-secondary-container px-3.5 py-1.5 text-xs font-semibold text-on-secondary-container"
				>
					<Icon name="google" class="h-3.5 w-3.5 shrink-0" />
					<span class="truncate">{unlistedAccount.email}</span>
				</div>

				{#if error}
					<div
						class="mt-4 rounded-2xl bg-error-container px-4 py-3 text-left text-sm font-medium text-on-error-container"
					>
						{error}
					</div>
				{/if}

				<div class="mt-5 text-left">
					<label
						for="access-request-note"
						class="mb-1.5 block text-xs font-semibold tracking-wider text-on-surface-variant uppercase"
					>
						Quick Note (Optional)
					</label>
					<input
						id="access-request-note"
						type="text"
						maxlength={300}
						bind:value={note}
						placeholder="e.g. Hey, it's Alex!"
						onkeydown={(e) => {
							if (e.key === 'Enter') handleRequestAccess();
						}}
						class="w-full rounded-2xl border border-outline-variant bg-surface-container-lowest px-4 py-2.5 text-sm text-on-surface placeholder:text-on-surface-variant/80 focus:border-primary focus:ring-2 focus:ring-primary/25 focus:outline-none"
					/>
				</div>

				<div class="mt-6 flex flex-col gap-2.5">
					<button
						type="button"
						onclick={handleRequestAccess}
						disabled={requestingAccess}
						class="inline-flex w-full items-center justify-center gap-2 rounded-full bg-primary px-5 py-2.5 text-sm font-bold text-on-primary transition-all hover:brightness-105 disabled:opacity-50 cursor-pointer"
					>
						{#if requestingAccess}
							<BrailleSpinner class="text-base text-on-primary" />
							Sending Request
						{:else}
							Request Access
						{/if}
					</button>
					<button
						type="button"
						onclick={resetToSignIn}
						class="w-full rounded-full border border-outline-variant bg-surface-container-lowest px-5 py-2.5 text-sm font-semibold text-on-surface transition-colors hover:bg-surface-container-high cursor-pointer"
					>
						Use a Different Account
					</button>
				</div>
			{/if}
		{:else}
			<div
				class="mx-auto mb-5 flex h-14 w-14 items-center justify-center rounded-full bg-primary-container text-on-primary-container"
			>
				<Icon name="lock" class="h-7 w-7" />
			</div>

			<h1 class="text-2xl font-bold text-on-surface">Sign in to Connections</h1>
			<p class="mt-2 text-sm text-on-surface-variant">
				Use your Google account to sign in or request invite access.
			</p>

			{#if infoMessage}
				<div
					class="mt-5 rounded-2xl bg-secondary-container px-4 py-3 text-left text-sm font-medium text-on-secondary-container"
				>
					{infoMessage}
				</div>
			{/if}

			{#if error}
				<div
					class="mt-5 rounded-2xl bg-error-container px-4 py-3 text-left text-sm font-medium text-on-error-container"
				>
					{error}
				</div>
			{/if}

			<div class="mt-6 flex min-h-12 items-center justify-center">
				{#if submitting}
					<p class="inline-flex items-center gap-2 text-sm font-medium text-on-surface-variant">
						<BrailleSpinner class="text-base text-primary" />
						<span>Signing in</span>
					</p>
				{:else}
					<div
						class="gsi-button-shell inline-flex items-center justify-center"
						bind:this={buttonEl}
					></div>
				{/if}
			</div>
		{/if}
	</div>
</div>
