<script lang="ts">
	import { onMount } from 'svelte';
	import BrailleSpinner from '#lib/components/BrailleSpinner.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import SelectMenu, { type SelectOption } from '#lib/components/SelectMenu.svelte';
	import { archiveState } from '#lib/state/archive.svelte.ts';
	import { gameStore } from '#lib/state/game.svelte.ts';
	import type { StatusFilter } from '#lib/types.ts';
	import {
		formatCreator,
		formatDate,
		formatModelName,
		formatThinkingLevel
	} from '#lib/utils/formatting.ts';

	onMount(() => {
		void archiveState.fetchInitial();
	});

	const modelFilterOptions = $derived<SelectOption[]>([
		{ value: 'all', label: 'All Models' },
		...archiveState.availableModels.map((m) => ({ value: m, label: formatModelName(m) }))
	]);

	const statusOptions: { value: StatusFilter; label: string }[] = [
		{ value: 'all', label: 'All' },
		{ value: 'unplayed', label: 'Unplayed' },
		{ value: 'in_progress', label: 'In Progress' },
		{ value: 'won', label: 'Won' },
		{ value: 'lost', label: 'Lost' }
	];

	function progressPercent(found: number, total: number): number {
		if (!total || total <= 0) return 0;
		return Math.min(100, Math.max(0, (found / total) * 100));
	}

	async function copyPuzzleLink(gameId: string) {
		if (typeof window === 'undefined') return;
		try {
			await navigator.clipboard.writeText(
				`${window.location.origin}/game/${encodeURIComponent(gameId)}`
			);
			gameStore.showToast('Puzzle link copied!');
		} catch (err) {
			console.error('Failed to copy link:', err);
			gameStore.showToast("Couldn't copy link to clipboard.");
		}
	}
</script>

<svelte:head>
	<title>Archive — Connections</title>
</svelte:head>

{#if archiveState.loading && !archiveState.loadedOnce}
	<div role="status" aria-live="polite" class="flex items-center justify-center py-16">
		<p class="inline-flex items-center gap-2 text-sm font-medium text-on-surface-variant">
			<BrailleSpinner class="text-base text-primary" />
			<span>Loading puzzle archive</span>
		</p>
	</div>
{:else if archiveState.error && !archiveState.loadedOnce}
	<div class="rounded-3xl bg-error-container p-6 text-center text-on-error-container">
		<p class="mb-4 text-sm font-semibold">{archiveState.error}</p>
		<button
			type="button"
			onclick={() => archiveState.fetchInitial(true)}
			class="rounded-full bg-error px-5 py-2 text-sm font-bold text-on-error cursor-pointer"
		>
			Retry
		</button>
	</div>
{:else if archiveState.games.length === 0}
	<div
		class="rounded-[28px] border border-outline-variant/60 bg-surface-container-low p-8 text-center"
	>
		<h1 class="text-lg font-bold text-on-surface">No games created yet</h1>
		<p class="mt-1 text-sm text-on-surface-variant">
			Be the first to generate a Connections puzzle!
		</p>
		<a
			href="/"
			class="mt-5 inline-flex items-center gap-2 rounded-full bg-primary px-5 py-2.5 text-sm font-bold text-on-primary no-underline"
		>
			<Icon name="sparkles" class="h-4 w-4" />
			Generate Game
		</a>
	</div>
{:else}
	<div class="flex flex-col gap-4 pb-6">
		<div class="flex items-start justify-between gap-2">
			<div>
				<h1 class="text-2xl font-bold tracking-tight text-on-surface">Game Archive</h1>
				<p class="text-sm text-on-surface-variant">
					Browse, filter, and replay puzzles created by the community.
				</p>
			</div>
			<button
				type="button"
				onclick={() => archiveState.fetchInitial(true)}
				disabled={archiveState.loading || archiveState.loadingMore}
				title="Refresh Archive"
				aria-label="Refresh Archive"
				class="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-surface-container-low text-on-surface-variant transition-colors hover:bg-surface-container-high hover:text-on-surface focus-visible:ring-2 focus-visible:ring-primary focus-visible:outline-none disabled:opacity-50 cursor-pointer"
			>
				<Icon name="refresh" class="h-5 w-5 {archiveState.loading ? 'animate-spin' : ''}" />
			</button>
		</div>

		{#if archiveState.refreshError}
			<div
				class="flex items-center justify-between gap-3 rounded-2xl bg-error-container px-4 py-3 text-xs font-semibold text-on-error-container"
			>
				<span>{archiveState.refreshError}</span>
				<button
					type="button"
					onclick={() => archiveState.fetchInitial(true)}
					class="shrink-0 rounded-full bg-error px-3 py-1 text-xs font-bold text-on-error cursor-pointer"
				>
					Retry
				</button>
			</div>
		{/if}

		<!-- Filter Panel -->
		<div
			class="flex flex-col gap-3 rounded-3xl border border-outline-variant/60 bg-surface-container-low p-4"
		>
			<div class="flex flex-col gap-2 sm:flex-row">
				<div class="relative flex-1">
					<span
						aria-hidden="true"
						class="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-on-surface-variant"
					>
						<Icon name="search" class="h-4 w-4" />
					</span>
					<input
						type="text"
						aria-label="Search puzzles by theme, creator, or model"
						bind:value={archiveState.searchQuery}
						placeholder="Search theme, creator, or model..."
						class="w-full rounded-full border border-outline-variant bg-surface-container-lowest py-2 pr-9 pl-10 text-sm text-on-surface placeholder:text-on-surface-variant/80 focus:border-primary focus:ring-2 focus:ring-primary/25 focus:outline-none"
					/>
					{#if archiveState.searchQuery}
						<button
							type="button"
							onclick={() => (archiveState.searchQuery = '')}
							aria-label="Clear search"
							class="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-full p-1 text-on-surface-variant hover:bg-surface-container-high cursor-pointer"
						>
							<Icon name="close" class="h-4 w-4" />
						</button>
					{/if}
				</div>

				<SelectMenu
					ariaLabel="Filter by model"
					pill
					options={modelFilterOptions}
					value={archiveState.modelFilter}
					onchange={(val) => (archiveState.modelFilter = val)}
					class="sm:w-52"
				/>
			</div>

			<div class="flex flex-wrap items-center justify-between gap-2">
				<div class="flex flex-wrap gap-1.5" role="group" aria-label="Filter by status">
					{#each statusOptions as opt (opt.value)}
						{@const active = archiveState.statusFilter === opt.value}
						<button
							type="button"
							aria-pressed={active}
							onclick={() => (archiveState.statusFilter = opt.value)}
							class="inline-flex items-center gap-1 rounded-full border px-3 py-1 text-xs font-semibold transition-colors focus-visible:ring-2 focus-visible:ring-primary focus-visible:outline-none cursor-pointer {active
								? 'border-secondary-container bg-secondary-container text-on-secondary-container'
								: 'border-outline-variant bg-surface-container-lowest text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface'}"
						>
							{#if active}
								<Icon name="check" class="h-3.5 w-3.5" />
							{/if}
							{opt.label}
						</button>
					{/each}
				</div>
				<span class="text-xs font-medium text-on-surface-variant">
					{archiveState.filteredGames.length} / {archiveState.games.length} loaded{archiveState.hasMore
						? '+'
						: ''}
				</span>
			</div>
		</div>

		{#if archiveState.loadMoreError}
			<div class="rounded-2xl bg-error-container px-4 py-3 text-sm text-on-error-container">
				{archiveState.loadMoreError}
			</div>
		{/if}

		{#if archiveState.filteredGames.length === 0}
			<div
				class="rounded-3xl border border-outline-variant/60 bg-surface-container-low p-8 text-center"
			>
				<p class="mb-3 text-sm font-semibold text-on-surface">
					No loaded puzzles match your filters
				</p>
				<div class="flex flex-wrap justify-center gap-2">
					{#if archiveState.hasActiveFilters}
						<button
							type="button"
							onclick={() => archiveState.clearFilters()}
							class="rounded-full border border-outline-variant bg-surface-container-lowest px-4 py-2 text-xs font-semibold text-on-surface hover:bg-surface-container-high cursor-pointer"
						>
							Clear Filters
						</button>
					{/if}
					{#if archiveState.hasMore}
						<button
							type="button"
							onclick={() => archiveState.loadMore()}
							disabled={archiveState.loadingMore || archiveState.loading}
							class="rounded-full bg-primary px-4 py-2 text-xs font-bold text-on-primary disabled:opacity-50 cursor-pointer"
						>
							{archiveState.loadingMore ? 'Loading...' : 'Load More Puzzles'}
						</button>
					{/if}
				</div>
			</div>
		{:else}
			<div class="flex flex-col gap-3">
				{#each archiveState.filteredGames as g (g.game_id)}
					{@const searchOn = g.use_google_search ?? false}
					{@const triesText = g.creation_tries === 1 ? '1 Try' : `${g.creation_tries} Tries`}
					<article
						class="rounded-3xl border border-outline-variant/60 bg-surface-container-low p-5 transition-colors hover:border-outline hover:bg-surface-container"
					>
						<div class="mb-3 flex items-start justify-between gap-3">
							<div class="min-w-0">
								<h2 class="text-base font-bold text-on-surface">Connections Puzzle</h2>
								{#if g.theme}
									<p class="mt-0.5 text-sm font-semibold text-tertiary italic">
										Theme: {g.theme}
									</p>
								{/if}
								<p class="mt-1 text-xs text-on-surface-variant">
									Created by <strong class="text-primary">{formatCreator(g.player_id)}</strong>
									on {formatDate(g.timestamp)}
								</p>
							</div>

							{#if !g.progress.started}
								<span
									class="shrink-0 rounded-full border border-outline-variant bg-surface-container-lowest px-2.5 py-0.5 text-xs font-semibold text-on-surface-variant"
								>
									Not Started
								</span>
							{:else if g.progress.completed && g.progress.won}
								<span
									class="shrink-0 rounded-full bg-diff-green-bg px-2.5 py-0.5 text-xs font-bold text-diff-green-fg"
								>
									Won
								</span>
							{:else if g.progress.completed}
								<span
									class="shrink-0 rounded-full bg-error-container px-2.5 py-0.5 text-xs font-bold text-on-error-container"
								>
									Lost
								</span>
							{:else}
								<span
									class="shrink-0 rounded-full bg-diff-yellow-bg px-2.5 py-0.5 text-xs font-bold text-diff-yellow-fg"
								>
									In Progress ({g.progress.connections_found}/{g.n_connections})
								</span>
							{/if}
						</div>

						<div class="mb-2 flex flex-wrap gap-1.5 text-xs font-semibold">
							<span class="rounded-lg bg-surface-container-high px-2.5 py-1 text-on-surface-variant">
								{g.n_connections} Groups · {g.n_entries} Words
							</span>
							<span class="rounded-lg bg-surface-container-high px-2.5 py-1 text-on-surface-variant">
								{triesText}
							</span>
						</div>

						<div class="mb-4 flex flex-wrap gap-1.5 text-xs font-semibold">
							<span class="rounded-lg bg-primary-container px-2.5 py-1 text-on-primary-container">
								{formatModelName(g.model_name)}
							</span>
							<span
								class="rounded-lg bg-secondary-container px-2.5 py-1 text-on-secondary-container"
							>
								Thinking: {formatThinkingLevel(g.model_thinking_level)}
							</span>
							<span class="rounded-lg bg-surface-container-high px-2.5 py-1 text-on-surface-variant">
								Temp: {g.model_generation_temperature}
							</span>
							<span
								class="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 {searchOn
									? 'bg-tertiary-container text-on-tertiary-container'
									: 'bg-surface-container-high text-on-surface-variant opacity-75'}"
							>
								<Icon name="google" class="h-3.5 w-3.5" />
								{searchOn ? 'Search: On' : 'Search: Off'}
							</span>
						</div>

						{#if g.progress.started && !g.progress.completed}
							<div class="mb-4">
								<div class="mb-1 flex justify-between text-xs text-on-surface-variant">
									<span>
										Progress ({g.progress.connections_found}/{g.n_connections} found)
									</span>
									<span>{g.progress.mistakes} mistakes</span>
								</div>
								<div class="h-1.5 w-full overflow-hidden rounded-full bg-surface-container-highest">
									<div
										class="h-full rounded-full bg-primary transition-all"
										style="width: {progressPercent(g.progress.connections_found, g.n_connections)}%"
									></div>
								</div>
							</div>
						{/if}

						<div class="flex items-center justify-end gap-2">
							<button
								type="button"
								onclick={() => copyPuzzleLink(g.game_id)}
								title="Copy Puzzle Link"
								aria-label="Copy Puzzle Link"
								class="inline-flex h-9 w-9 items-center justify-center rounded-full border border-outline-variant bg-surface-container-lowest text-on-surface-variant transition-colors hover:bg-surface-container-high hover:text-on-surface focus-visible:ring-2 focus-visible:ring-primary focus-visible:outline-none cursor-pointer"
							>
								<Icon name="link" class="h-4 w-4" />
							</button>
							<a
								href={`/game/${encodeURIComponent(g.game_id)}`}
								class="inline-flex items-center rounded-full px-5 py-2 text-xs font-bold no-underline transition-all focus-visible:ring-2 focus-visible:ring-primary focus-visible:outline-none {g
									.progress.completed
									? 'border border-outline-variant bg-surface-container-lowest text-on-surface hover:bg-surface-container-high'
									: 'bg-primary text-on-primary hover:brightness-105'}"
							>
								{g.progress.completed
									? 'Review Game'
									: g.progress.started
										? 'Resume Game'
										: 'Play Game'}
							</a>
						</div>
					</article>
				{/each}
			</div>

			{#if archiveState.hasMore}
				<div class="flex justify-center pt-2">
					<button
						type="button"
						onclick={() => archiveState.loadMore()}
						disabled={archiveState.loadingMore || archiveState.loading}
						class="inline-flex items-center gap-2 rounded-full border border-outline-variant bg-surface-container-lowest px-6 py-2.5 text-sm font-semibold text-on-surface transition-colors hover:bg-surface-container-high disabled:opacity-50 cursor-pointer"
					>
						{#if archiveState.loadingMore}
							<BrailleSpinner class="text-base text-primary" />
							Loading more puzzles
						{:else}
							Load More Puzzles
						{/if}
					</button>
				</div>
			{/if}
		{/if}
	</div>
{/if}
