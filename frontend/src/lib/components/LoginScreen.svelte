<script lang="ts">
	import { ApiError, apiRequest } from '#lib/api/client.ts';
	import Icon from '#lib/components/Icon.svelte';
	import { themeState } from '#lib/state/theme.svelte.ts';

	interface GoogleCredentialResponse {
		credential?: string;
	}

	let {
		googleClientId,
		initialError = '',
		onAuthenticated
	}: {
		googleClientId: string;
		initialError?: string;
		onAuthenticated: () => void;
	} = $props();

	let buttonEl = $state<HTMLDivElement | null>(null);
	let scriptReady = $state(false);
	let submitting = $state(false);
	let error = $state('');

	$effect(() => {
		error = initialError;
	});

	$effect(() => {
		if (!googleClientId) {
			error = 'Google Sign-In is not configured on this server.';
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
		if (existing) {
			existing.addEventListener('load', onLoad);
			return () => existing.removeEventListener('load', onLoad);
		}
		const script = document.createElement('script');
		script.src = 'https://accounts.google.com/gsi/client';
		script.async = true;
		script.defer = true;
		script.onload = onLoad;
		script.onerror = () => {
			error = 'Failed to load Google Sign-In. Please refresh and try again.';
		};
		document.head.appendChild(script);
		return () => {
			script.onload = null;
			script.onerror = null;
		};
	});

	$effect(() => {
		const mode = themeState.mode;
		if (!scriptReady || !googleClientId || !buttonEl || !window.google?.accounts?.id) return;

		const handleCredential = async (response: GoogleCredentialResponse) => {
			if (!response.credential) {
				error = 'Google Sign-In did not return a credential.';
				return;
			}
			submitting = true;
			error = '';
			try {
				await apiRequest<{ email: string }>('/auth/google', {
					method: 'POST',
					body: { credential: response.credential }
				});
				onAuthenticated();
			} catch (err: unknown) {
				if (err instanceof ApiError) {
					error = err.detail || 'Sign-in failed.';
				} else {
					error = 'Sign-in failed. Please try again.';
				}
			} finally {
				submitting = false;
			}
		};

		buttonEl.replaceChildren();
		window.google.accounts.id.initialize({
			client_id: googleClientId,
			callback: handleCredential
		});
		window.google.accounts.id.renderButton(buttonEl, {
			theme: mode === 'dark' ? 'filled_black' : 'outline',
			size: 'large',
			shape: 'pill',
			width: 280,
			text: 'signin_with'
		});
	});
</script>

<div class="flex flex-col items-center py-10">
	<div
		class="w-full max-w-md rounded-[28px] border border-outline-variant bg-surface-container-low p-8 text-center"
	>
		<div
			class="mx-auto mb-5 flex h-14 w-14 items-center justify-center rounded-full bg-primary-container text-on-primary-container"
		>
			<Icon name="lock" class="h-7 w-7" />
		</div>

		<h2 class="text-2xl font-bold text-on-surface">Sign in to Connections</h2>
		<p class="mt-2 text-sm text-on-surface-variant">
			Use an authorized Google account to create puzzles, play, and track your stats.
		</p>

		{#if error}
			<div
				class="mt-5 rounded-2xl bg-error-container px-4 py-3 text-left text-sm font-medium text-on-error-container"
			>
				{error}
			</div>
		{/if}

		<div class="mt-6 flex min-h-12 items-center justify-center">
			{#if submitting}
				<span
					class="h-7 w-7 animate-spin rounded-full border-3 border-primary border-t-transparent"
				></span>
			{:else}
				<div bind:this={buttonEl}></div>
			{/if}
		</div>
	</div>
</div>
