<script lang="ts">
	import '../app.css';
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import AdminAccessDialog from '#lib/components/AdminAccessDialog.svelte';
	import BrailleSpinner from '#lib/components/BrailleSpinner.svelte';
	import Icon, { type IconName } from '#lib/components/Icon.svelte';
	import LoginScreen from '#lib/components/LoginScreen.svelte';
	import SettingsDialog from '#lib/components/SettingsDialog.svelte';
	import Snackbar from '#lib/components/Snackbar.svelte';
	import ThemePicker from '#lib/components/ThemePicker.svelte';
	import { authState } from '#lib/state/auth.svelte.ts';
	import { gameStore } from '#lib/state/game.svelte.ts';
	import { settingsState } from '#lib/state/settings.svelte.ts';
	import { themeState } from '#lib/state/theme.svelte.ts';
	import { SOURCE_REPO_URL } from '#lib/utils/formatting.ts';

	let { children } = $props();

	onMount(() => {
		themeState.init();
		settingsState.init();
		void authState.init();
	});

	const navItems = $derived<
		{ key: string; href: string; label: string; icon: IconName; match: (p: string) => boolean }[]
	>([
		{
			key: 'play',
			href: gameStore.gameState
				? `/game/${encodeURIComponent(gameStore.gameState.game_id)}`
				: '/',
			label: 'Play',
			icon: 'play',
			match: (p) => p === '/' || p.startsWith('/game/')
		},
		{
			key: 'profile',
			href: '/profile',
			label: 'Profile',
			icon: 'profile',
			match: (p) => p.startsWith('/profile')
		},
		{
			key: 'archive',
			href: '/archive',
			label: 'Archive',
			icon: 'archive',
			match: (p) => p.startsWith('/archive')
		}
	]);

	const pathname = $derived(page.url.pathname);

	async function handleLogout() {
		const ok = await authState.logout();
		if (!ok && authState.logoutError) {
			gameStore.showToast(authState.logoutError);
		}
	}
</script>

<div class="flex min-h-screen flex-col bg-surface text-on-surface">
	<div class="mx-auto flex w-full max-w-xl flex-1 flex-col px-4">
		<!-- Material 3 Header -->
		<header class="pt-3 pb-4 sm:pt-4">
			<!-- Utility Controls -->
			<div class="relative flex items-center justify-end gap-0.5">
				<ThemePicker />
				{#if authState.checked && authState.authenticated}
					{#if authState.isAdmin}
						<button
							type="button"
							onclick={() => (authState.adminDialogOpen = true)}
							aria-label="Access Management"
							title="Access Management"
							class="relative inline-flex h-9 w-9 items-center justify-center rounded-full text-on-surface-variant transition-colors hover:bg-surface-container-high hover:text-on-surface focus-visible:ring-2 focus-visible:ring-primary focus-visible:outline-none sm:h-10 sm:w-10 cursor-pointer"
						>
							<Icon name="shield" class="h-5 w-5" />
							{#if authState.pendingAccessRequests > 0}
								<span
									class="absolute top-1 right-1 inline-flex h-4 min-w-4 items-center justify-center rounded-full bg-primary px-1 text-[10px] font-bold leading-none text-on-primary"
								>
									{authState.pendingAccessRequests}
								</span>
							{/if}
						</button>
					{/if}
					<button
						type="button"
						onclick={() => (settingsState.open = true)}
						aria-label="Game Settings"
						title="Game Settings"
						class="inline-flex h-9 w-9 items-center justify-center rounded-full text-on-surface-variant transition-colors hover:bg-surface-container-high hover:text-on-surface focus-visible:ring-2 focus-visible:ring-primary focus-visible:outline-none sm:h-10 sm:w-10 cursor-pointer"
					>
						<Icon name="settings" class="h-5 w-5" />
					</button>
					{#if authState.required}
						<button
							type="button"
							onclick={handleLogout}
							aria-label="Sign Out"
							title="Sign Out"
							class="inline-flex h-9 w-9 items-center justify-center rounded-full text-on-surface-variant transition-colors hover:bg-surface-container-high hover:text-on-surface focus-visible:ring-2 focus-visible:ring-primary focus-visible:outline-none sm:h-10 sm:w-10 cursor-pointer"
						>
							<Icon name="logout" class="h-5 w-5" />
						</button>
					{/if}
				{/if}
			</div>

			<!-- Centered Wordmark -->
			<div class="mt-1 text-center">
				<a
					href="/"
					onclick={() => gameStore.exitGame()}
					class="inline-block text-3xl font-extrabold tracking-tight text-on-surface no-underline sm:text-4xl"
				>
					Connections
				</a>
			</div>

			<!-- Centered Material 3 Segmented Navigation Tabs -->
			{#if authState.checked && authState.authenticated}
				<nav
					aria-label="Primary navigation"
					class="mt-4 flex justify-center border-b border-outline-variant/60 pb-4 sm:mt-5"
				>
					<div
						class="inline-flex items-center gap-1 rounded-full border border-outline-variant/50 bg-surface-container-low p-1"
					>
						{#each navItems as item (item.key)}
							{@const active = item.match(pathname)}
							<a
								href={item.href}
								aria-current={active ? 'page' : undefined}
								class="inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-sm font-semibold no-underline transition-colors focus-visible:ring-2 focus-visible:ring-primary focus-visible:outline-none sm:px-5 {active
									? 'bg-secondary-container text-on-secondary-container'
									: 'text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface'}"
							>
								<Icon name={item.icon} class="h-4 w-4" />
								{item.label}
							</a>
						{/each}
					</div>
				</nav>
			{/if}
		</header>

		<!-- Main Content -->
		<main class="flex-1 pt-2 pb-10">
			{#if !authState.checked}
				<div role="status" aria-live="polite" class="flex items-center justify-center py-20">
					<p class="inline-flex items-center gap-2 text-sm font-medium text-on-surface-variant">
						<BrailleSpinner class="text-base text-primary" />
						<span>Loading</span>
					</p>
				</div>
			{:else if authState.initError}
				<div class="flex flex-col items-center py-10">
					<div
						class="w-full max-w-md rounded-[28px] border border-outline-variant/50 bg-surface-container-low px-6 py-8 text-center sm:p-9"
					>
						<h1 class="text-xl font-bold text-on-surface">Connection Issue</h1>
						<p class="mt-2 text-sm text-on-surface-variant">{authState.initError}</p>
						<button
							type="button"
							onclick={() => authState.init()}
							class="mt-6 rounded-full bg-primary px-6 py-2.5 text-sm font-bold text-on-primary transition-all hover:brightness-105 cursor-pointer"
						>
							Retry
						</button>
					</div>
				</div>
			{:else if !authState.authenticated}
				<LoginScreen
					googleClientId={authState.googleClientId}
					initialError={authState.error}
					onAuthenticated={(me) => authState.onAuthenticated(me)}
				/>
			{:else}
				{@render children()}
			{/if}
		</main>

		<!-- AGPLv3 Section 13 & Attribution Footer -->
		<footer
			class="border-t border-outline-variant/40 py-5 text-center text-xs text-on-surface-variant/80"
		>
			<p class="flex flex-wrap items-center justify-center gap-x-2 gap-y-1">
				<span>Open source under</span>
				<a
					href={`${SOURCE_REPO_URL}/blob/main/LICENSE`}
					target="_blank"
					rel="noopener noreferrer"
					class="font-semibold text-on-surface-variant underline decoration-outline-variant underline-offset-2 transition-colors hover:text-primary"
				>
					AGPL-3.0-or-later
				</a>
				<span aria-hidden="true">·</span>
				<a
					href={SOURCE_REPO_URL}
					target="_blank"
					rel="noopener noreferrer"
					class="font-semibold text-on-surface-variant underline decoration-outline-variant underline-offset-2 transition-colors hover:text-primary"
				>
					Source Code
				</a>
			</p>
			<p class="mt-1 text-[11px] opacity-80">
				Independent open-source puzzle project · Not affiliated with The New York Times.
			</p>
		</footer>
	</div>

	<SettingsDialog />
	<AdminAccessDialog />
	<Snackbar />
</div>
