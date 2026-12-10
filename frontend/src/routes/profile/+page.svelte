<script lang="ts">
	import { onMount } from 'svelte';
	import BrailleSpinner from '#lib/components/BrailleSpinner.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import { authState } from '#lib/state/auth.svelte.ts';

	onMount(() => {
		if (!authState.player && !authState.playerLoading) {
			void authState.fetchPlayer();
		}
	});

	const player = $derived(authState.player);
	const winRate = $derived(
		player && player.games_played > 0
			? Math.round((player.games_won / player.games_played) * 100)
			: 0
	);
	const accuracy = $derived(
		player && player.submissions > 0
			? Math.round((player.correct_submissions / player.submissions) * 100)
			: 0
	);

	const mistakeBars = $derived.by(() => {
		if (!player) return [];
		const items = [
			{ label: '0 Mistakes (Perfect)', value: player.zero_mistakes || 0, bar: 'bg-diff-green-bar' },
			{ label: '1 Mistake', value: player.one_mistake || 0, bar: 'bg-primary' },
			{ label: '2 Mistakes', value: player.two_mistakes || 0, bar: 'bg-diff-yellow-bar' },
			{ label: '3 Mistakes', value: player.three_mistakes || 0, bar: 'bg-diff-purple-bar' },
			{ label: '4 Mistakes (Lost)', value: player.four_mistakes || 0, bar: 'bg-error' }
		];
		const maxVal = Math.max(...items.map((i) => i.value), 1);
		return items.map((i) => ({ ...i, pct: (i.value / maxVal) * 100 }));
	});

	const firstCategoryBars = $derived.by(() => {
		if (!player) return [];
		const items = [
			{
				label: 'Straightforward',
				value: player.straightforward_first || 0,
				pill: 'bg-diff-yellow-bg text-diff-yellow-fg',
				bar: 'bg-diff-yellow-bar'
			},
			{
				label: 'Challenging',
				value: player.challenging_first || 0,
				pill: 'bg-diff-green-bg text-diff-green-fg',
				bar: 'bg-diff-green-bar'
			},
			{
				label: 'Subtle',
				value: player.subtle_first || 0,
				pill: 'bg-diff-blue-bg text-diff-blue-fg',
				bar: 'bg-diff-blue-bar'
			},
			{
				label: 'Tricky',
				value: player.tricky_first || 0,
				pill: 'bg-diff-purple-bg text-diff-purple-fg',
				bar: 'bg-diff-purple-bar'
			}
		];
		const maxVal = Math.max(...items.map((i) => i.value), 1);
		return items.map((i) => ({ ...i, pct: (i.value / maxVal) * 100 }));
	});

	const submissionBars = $derived.by(() => {
		if (!player) return [];
		const items = [
			{ label: 'Correct Guesses', value: player.correct_submissions || 0, bar: 'bg-diff-green-bar' },
			{
				label: 'One-Away Guesses',
				value: player.one_away_submissions || 0,
				bar: 'bg-diff-yellow-bar'
			},
			{ label: 'Repeat Guesses', value: player.repeat_submissions || 0, bar: 'bg-diff-blue-bar' },
			{ label: 'Incorrect Guesses', value: player.incorrect_submissions || 0, bar: 'bg-error' }
		];
		const maxVal = Math.max(...items.map((i) => i.value), 1);
		return items.map((i) => ({ ...i, pct: (i.value / maxVal) * 100 }));
	});
</script>

<svelte:head>
	<title>Profile — Connections</title>
</svelte:head>

{#if !player && authState.playerError}
	<div class="rounded-3xl bg-error-container p-6 text-center text-on-error-container">
		<p class="mb-4 text-sm font-semibold">{authState.playerError}</p>
		<button
			type="button"
			onclick={() => authState.fetchPlayer()}
			class="rounded-full bg-error px-5 py-2 text-sm font-bold text-on-error cursor-pointer"
		>
			Retry
		</button>
	</div>
{:else if !player}
	<div role="status" aria-live="polite" class="flex items-center justify-center py-16">
		<p class="inline-flex items-center gap-2 text-sm font-medium text-on-surface-variant">
			<BrailleSpinner class="text-base text-primary" />
			<span>Loading player profile</span>
		</p>
	</div>
{:else}
	<div class="flex flex-col gap-4 pb-6">
		<!-- Profile Header Card -->
		<div
			class="flex items-center gap-4 rounded-[28px] bg-primary-container p-6 text-on-primary-container"
		>
			<div
				class="flex h-14 w-14 shrink-0 items-center justify-center rounded-full bg-primary text-on-primary"
			>
				<Icon name="profile" class="h-7 w-7" />
			</div>
			<div class="min-w-0 flex-1">
				<h1 class="truncate text-lg font-bold sm:text-xl">{player.player_id}</h1>
				<span
					class="mt-1 inline-block rounded-full bg-surface-container-lowest/70 px-3 py-0.5 text-xs font-semibold text-on-surface"
				>
					{player.player_id === 'local-player' ? 'Local Developer' : 'Signed in with Google'}
				</span>
			</div>
		</div>

		<!-- Hero KPI Tiles -->
		<div class="grid grid-cols-2 gap-3">
			<div
				class="flex flex-col items-center rounded-3xl border border-outline-variant/60 bg-surface-container-low p-5 text-center"
			>
				<div
					class="mb-2 flex h-10 w-10 items-center justify-center rounded-full bg-primary-container text-on-primary-container"
				>
					<Icon name="trophy" class="h-5 w-5" />
				</div>
				<span class="text-xs font-semibold tracking-wider text-on-surface-variant uppercase">
					Perfect Games
				</span>
				<span class="mt-1 text-3xl font-extrabold text-on-surface">{player.zero_mistakes}</span>
			</div>

			<div
				class="flex flex-col items-center rounded-3xl border border-outline-variant/60 bg-surface-container-low p-5 text-center"
			>
				<div
					class="mb-2 flex h-10 w-10 items-center justify-center rounded-full bg-secondary-container text-on-secondary-container"
				>
					<Icon name="chart" class="h-5 w-5" />
				</div>
				<span class="text-xs font-semibold tracking-wider text-on-surface-variant uppercase">
					Win Rate
				</span>
				<span class="mt-1 text-3xl font-extrabold text-primary">{winRate}%</span>
			</div>
		</div>

		<!-- Game Records -->
		<section
			class="rounded-3xl border border-outline-variant/60 bg-surface-container-low p-5 sm:p-6"
		>
			<h2 class="mb-4 flex items-center gap-2 text-base font-bold text-on-surface">
				<Icon name="chart" class="h-5 w-5 text-primary" />
				Game Records
			</h2>
			<div class="grid grid-cols-3 gap-2.5 text-center">
				<div class="rounded-2xl bg-surface-container p-3">
					<p class="text-2xl font-extrabold text-on-surface">{player.games_played}</p>
					<p class="text-xs font-medium text-on-surface-variant">Played</p>
				</div>
				<div class="rounded-2xl bg-surface-container p-3">
					<p class="text-2xl font-extrabold text-primary">{player.games_won}</p>
					<p class="text-xs font-medium text-on-surface-variant">Won</p>
				</div>
				<div class="rounded-2xl bg-surface-container p-3">
					<p class="text-2xl font-extrabold text-error">{player.games_lost}</p>
					<p class="text-xs font-medium text-on-surface-variant">Lost</p>
				</div>
			</div>
			<div class="mt-5">
				<div class="mb-1.5 flex justify-between text-xs font-semibold">
					<span class="text-on-surface-variant">Submission Accuracy</span>
					<span class="text-on-surface">
						{accuracy}% ({player.correct_submissions}/{player.submissions})
					</span>
				</div>
				<div class="h-2.5 w-full overflow-hidden rounded-full bg-surface-container-highest">
					<div
						class="h-full rounded-full bg-primary transition-all duration-500"
						style="width: {accuracy}%"
					></div>
				</div>
			</div>
		</section>

		<!-- Mistake Distribution -->
		<section
			class="rounded-3xl border border-outline-variant/60 bg-surface-container-low p-5 sm:p-6"
		>
			<h2 class="mb-4 text-base font-bold text-on-surface">Mistake Distribution</h2>
			<div class="space-y-3">
				{#each mistakeBars as item (item.label)}
					<div>
						<div class="mb-1 flex justify-between text-xs font-semibold">
							<span class="text-on-surface-variant">{item.label}</span>
							<span class="text-on-surface">{item.value}</span>
						</div>
						<div class="h-2 w-full overflow-hidden rounded-full bg-surface-container-highest">
							<div
								class="h-full rounded-full transition-all duration-500 {item.bar}"
								style="width: {item.pct}%"
							></div>
						</div>
					</div>
				{/each}
			</div>
		</section>

		<!-- First Discovered Categories -->
		<section
			class="rounded-3xl border border-outline-variant/60 bg-surface-container-low p-5 sm:p-6"
		>
			<h2 class="mb-1 flex items-center gap-2 text-base font-bold text-on-surface">
				<Icon name="star" class="h-5 w-5 text-primary" />
				First Discovered Categories
			</h2>
			<p class="mb-4 text-xs text-on-surface-variant">
				Which difficulty tier you solve first in each session:
			</p>
			<div class="space-y-3">
				{#each firstCategoryBars as item (item.label)}
					<div>
						<div class="mb-1.5 flex items-center justify-between">
							<span class="rounded-lg px-2.5 py-0.5 text-xs font-bold {item.pill}">
								{item.label}
							</span>
							<span class="text-xs font-bold text-on-surface">{item.value}</span>
						</div>
						<div class="h-2 w-full overflow-hidden rounded-full bg-surface-container-highest">
							<div
								class="h-full rounded-full transition-all duration-500 {item.bar}"
								style="width: {item.pct}%"
							></div>
						</div>
					</div>
				{/each}
			</div>
		</section>

		<!-- Submission Breakdown -->
		<section
			class="rounded-3xl border border-outline-variant/60 bg-surface-container-low p-5 sm:p-6"
		>
			<div class="mb-4 flex items-baseline justify-between">
				<h2 class="text-base font-bold text-on-surface">Submission Details</h2>
				<span class="text-xs font-semibold text-on-surface-variant">
					Total: <strong class="text-on-surface">{player.submissions}</strong>
				</span>
			</div>
			<div class="space-y-3">
				{#each submissionBars as item (item.label)}
					<div>
						<div class="mb-1 flex justify-between text-xs font-semibold">
							<span class="text-on-surface-variant">{item.label}</span>
							<span class="text-on-surface">{item.value}</span>
						</div>
						<div class="h-2 w-full overflow-hidden rounded-full bg-surface-container-highest">
							<div
								class="h-full rounded-full transition-all duration-500 {item.bar}"
								style="width: {item.pct}%"
							></div>
						</div>
					</div>
				{/each}
			</div>
		</section>
	</div>
{/if}
