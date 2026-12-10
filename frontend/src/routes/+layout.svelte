<script lang="ts">
	import '../app.css';
	import { onMount } from 'svelte';
	import { page } from '$app/state';
	import AdminAccessDialog from '#lib/components/AdminAccessDialog.svelte';
	import Icon, { type IconName } from '#lib/components/Icon.svelte';
	import LoginScreen from '#lib/components/LoginScreen.svelte';
	import SettingsDialog from '#lib/components/SettingsDialog.svelte';
	import Snackbar from '#lib/components/Snackbar.svelte';
	import ThemePicker from '#lib/components/ThemePicker.svelte';
	import { authState } from '#lib/state/auth.svelte.ts';
	import { gameStore } from '#lib/state/game.svelte.ts';
	import { settingsState } from '#lib/state/settings.svelte.ts';
	import { themeState } from '#lib/state/theme.svelte.ts';

	let { children } = $props();

	onMount(() => {
		themeState.init();
		authState.init();
	});

	const navItems = $derived<
		{ key: string; href: string; label: string; icon: IconName; match: (p: string) => boolean }[]
	>([
		{
			key: 'play',
			href: gameStore.gameState ? `/game/${gameStore.gameState.game_id}` : '/',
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
</script>

<div class="min-h-screen bg-surface pb-12 text-on-surface">
	<div class="mx-auto max-w-xl px-4">
		<!-- Material 3 Header (inline bar on mobile, centered wordmark on sm+) -->
		<header class="pt-5 pb-4 sm:relative sm:pt-6">
			<div class="flex items-center justify-between gap-2 sm:block">
				<!-- Wordmark -->
				<div class="sm:text-center">
					<a
						href="/"
						class="inline-block text-2xl font-extrabold tracking-tight text-on-surface no-underline sm:text-4xl"
					>
						Connections
					</a>
				</div>

				<!-- Utility Controls -->
				<div class="flex shrink-0 items-center gap-0.5 sm:absolute sm:top-5 sm:right-0">
					<ThemePicker />
					{#if authState.checked && authState.authenticated}
						{#if authState.isAdmin}
							<button
								type="button"
								onclick={() => (authState.adminDialogOpen = true)}
								aria-label="Access Management"
								title="Access Management"
								class="relative inline-flex h-9 w-9 items-center justify-center rounded-full text-on-surface-variant transition-colors hover:bg-surface-container-high hover:text-on-surface sm:h-10 sm:w-10 cursor-pointer"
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
							class="inline-flex h-9 w-9 items-center justify-center rounded-full text-on-surface-variant transition-colors hover:bg-surface-container-high hover:text-on-surface sm:h-10 sm:w-10 cursor-pointer"
						>
							<Icon name="settings" class="h-5 w-5" />
						</button>
						{#if authState.required}
							<button
								type="button"
								onclick={() => authState.logout()}
								aria-label="Sign Out"
								title="Sign Out"
								class="inline-flex h-9 w-9 items-center justify-center rounded-full text-on-surface-variant transition-colors hover:bg-surface-container-high hover:text-on-surface sm:h-10 sm:w-10 cursor-pointer"
							>
								<Icon name="logout" class="h-5 w-5" />
							</button>
						{/if}
					{/if}
				</div>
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
								class="inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-sm font-semibold no-underline transition-colors sm:px-5 {active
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
		<main class="pt-2">
			{#if !authState.checked}
				<div class="flex flex-col items-center justify-center gap-3 py-20">
					<span
						class="h-8 w-8 animate-spin rounded-full border-3 border-primary border-t-transparent"
					></span>
					<p class="text-sm font-medium text-on-surface-variant">Loading...</p>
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
	</div>

	<SettingsDialog />
	<AdminAccessDialog />
	<Snackbar />
</div>
