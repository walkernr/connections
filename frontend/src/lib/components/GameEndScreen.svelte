<script lang="ts">
	import { onDestroy } from 'svelte';
	import BrailleSpinner from '#lib/components/BrailleSpinner.svelte';
	import GameMetadataBar from '#lib/components/GameMetadataBar.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import SolvedConnectionBanner from '#lib/components/SolvedConnectionBanner.svelte';
	import { gameStore } from '#lib/state/game.svelte.ts';
	import { settingsState } from '#lib/state/settings.svelte.ts';
	import type { TrueConnection } from '#lib/types.ts';
	import { buildShareableResults, difficultyOrder } from '#lib/utils/formatting.ts';

	let {
		onPlayAgain,
		onExit
	}: {
		onPlayAgain: () => void;
		onExit: () => void;
	} = $props();

	let revealed = $state<TrueConnection[]>([]);
	let copiedResults = $state(false);
	let copiedLink = $state(false);
	let resultsTimer: ReturnType<typeof setTimeout> | null = null;
	let linkTimer: ReturnType<typeof setTimeout> | null = null;

	const gs = $derived(gameStore.gameState);
	const solution = $derived(gameStore.fullGameSolution);

	onDestroy(() => {
		if (resultsTimer) clearTimeout(resultsTimer);
		if (linkTimer) clearTimeout(linkTimer);
	});

	$effect(() => {
		if (!gs || !solution) {
			revealed = [];
			return;
		}
		const found = gs.true_connections || [];
		const foundSet = new Set(found.map((c) => `${c.difficulty}:${c.description}`));
		const unfound = solution.true_connections
			.filter((c) => !foundSet.has(`${c.difficulty}:${c.description}`))
			.sort(
				(a, b) =>
					(difficultyOrder[a.difficulty.toLowerCase()] || 5) -
					(difficultyOrder[b.difficulty.toLowerCase()] || 5)
			);

		const ordered = [...found, ...unfound];
		revealed = [];
		const timers: ReturnType<typeof setTimeout>[] = [];
		let delay = 0;

		for (const conn of ordered) {
			const key = `${conn.difficulty}:${conn.description}`;
			delay += foundSet.has(key) ? 160 : 900;
			timers.push(
				setTimeout(() => {
					if (!revealed.some((r) => `${r.difficulty}:${r.description}` === key)) {
						revealed = [...revealed, conn];
					}
				}, delay)
			);
		}

		return () => {
			for (const t of timers) clearTimeout(t);
		};
	});

	async function handleShareResults() {
		if (!gs || !solution) return;
		const text = buildShareableResults(gs, solution);
		try {
			await navigator.clipboard.writeText(text);
			copiedResults = true;
			gameStore.showToast('Copied emoji results!');
			if (resultsTimer) clearTimeout(resultsTimer);
			resultsTimer = setTimeout(() => (copiedResults = false), 2000);
		} catch (err) {
			console.error('Failed to copy results:', err);
			gameStore.showToast("Couldn't copy to clipboard.");
		}
	}

	async function handleCopyLink() {
		if (!gs || typeof window === 'undefined') return;
		const url = `${window.location.origin}/game/${encodeURIComponent(gs.game_id)}`;
		try {
			await navigator.clipboard.writeText(url);
			copiedLink = true;
			gameStore.showToast('Puzzle link copied!');
			if (linkTimer) clearTimeout(linkTimer);
			linkTimer = setTimeout(() => (copiedLink = false), 2000);
		} catch (err) {
			console.error('Failed to copy puzzle link:', err);
			gameStore.showToast("Couldn't copy link to clipboard.");
		}
	}
</script>

{#if gs}
	<div class="py-2 text-center">
		<h1 class="mb-4 text-3xl font-extrabold tracking-tight text-on-surface">
			{gs.won ? 'Congratulations!' : 'Next time!'}
		</h1>

		<GameMetadataBar gameState={gs} />

		<div class="my-4">
			{#if gameStore.solutionError}
				<div
					class="flex flex-col items-center gap-3 rounded-2xl bg-error-container px-4 py-4 text-sm text-on-error-container"
				>
					<p class="font-semibold">{gameStore.solutionError}</p>
					<button
						type="button"
						onclick={() => gs && gameStore.fetchSolutionIfEnded(gs)}
						class="rounded-full bg-error px-4 py-1.5 text-xs font-bold text-on-error cursor-pointer"
					>
						Retry Loading Solution
					</button>
				</div>
			{:else if !solution}
				<div role="status" aria-live="polite" class="flex justify-center py-6">
					<p class="inline-flex items-center gap-2 text-sm font-medium text-on-surface-variant">
						<BrailleSpinner class="text-base text-primary" />
						<span>Loading solution</span>
					</p>
				</div>
			{:else}
				{#each revealed as conn, idx (`${conn.difficulty}:${conn.description}:${idx}`)}
					<SolvedConnectionBanner connection={conn} />
				{/each}
			{/if}
		</div>

		<div class="mt-4 flex flex-wrap items-center justify-center gap-2">
			<button
				type="button"
				onclick={handleShareResults}
				disabled={!solution}
				class="inline-flex items-center gap-2 rounded-full bg-secondary-container px-5 py-2.5 text-sm font-semibold text-on-secondary-container transition-all hover:brightness-105 disabled:opacity-40 cursor-pointer"
			>
				<Icon name={copiedResults ? 'check' : 'copy'} class="h-4 w-4" />
				{copiedResults ? 'Copied Results!' : 'Share Results'}
			</button>
			<button
				type="button"
				onclick={handleCopyLink}
				class="inline-flex items-center gap-2 rounded-full border border-outline-variant bg-surface-container-lowest px-4 py-2.5 text-sm font-semibold text-on-surface transition-colors hover:bg-surface-container-high cursor-pointer"
			>
				<Icon name={copiedLink ? 'check' : 'link'} class="h-4 w-4" />
				{copiedLink ? 'Link Copied!' : 'Copy Puzzle Link'}
			</button>
		</div>

		<div class="mx-auto mt-6 max-w-sm text-left">
			<label
				for="next-theme-input"
				class="mb-1.5 block text-xs font-semibold tracking-wider text-on-surface-variant uppercase"
			>
				Next Puzzle Theme (Optional)
			</label>
			<input
				id="next-theme-input"
				type="text"
				maxlength={150}
				bind:value={settingsState.puzzleTheme}
				placeholder="e.g. Space Exploration, Cooking, Retro"
				onkeydown={(e) => {
					if (e.key === 'Enter') onPlayAgain();
				}}
				class="w-full rounded-2xl border border-outline-variant bg-surface-container-lowest px-4 py-2.5 text-sm text-on-surface placeholder:text-on-surface-variant/80 focus:border-primary focus:ring-2 focus:ring-primary/25 focus:outline-none"
			/>
		</div>

		<div class="mt-6 flex items-center justify-center gap-3">
			<button
				type="button"
				onclick={onExit}
				class="rounded-full border border-outline-variant bg-surface-container-lowest px-6 py-2.5 text-sm font-semibold text-on-surface transition-colors hover:bg-surface-container-high cursor-pointer"
			>
				Exit to Home
			</button>
			<button
				type="button"
				onclick={onPlayAgain}
				class="rounded-full bg-primary px-6 py-2.5 text-sm font-bold text-on-primary transition-all hover:brightness-105 active:scale-95 cursor-pointer"
			>
				Play Again
			</button>
		</div>
	</div>
{/if}
