<script lang="ts">
	import { flip } from 'svelte/animate';
	import BrailleSpinner from '#lib/components/BrailleSpinner.svelte';
	import GameMetadataBar from '#lib/components/GameMetadataBar.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import SolvedConnectionBanner from '#lib/components/SolvedConnectionBanner.svelte';
	import WordTile from '#lib/components/WordTile.svelte';
	import { authState } from '#lib/state/auth.svelte.ts';
	import { gameStore } from '#lib/state/game.svelte.ts';
	import { settingsState } from '#lib/state/settings.svelte.ts';

	let { onExit }: { onExit: () => void } = $props();

	const gs = $derived(gameStore.gameState);
	const mistakesRemaining = $derived(gs ? Math.max(0, gs.max_mistakes - gs.mistakes) : 0);
	const canSubmit = $derived(
		Boolean(gs && gameStore.selectedIds.length === gs.n_entries && !gameStore.submitting)
	);

	function handleKeydown(e: KeyboardEvent) {
		if (!gs || gs.won || gs.lost || settingsState.open || authState.adminDialogOpen) return;
		if (typeof document !== 'undefined' && document.querySelector('[aria-modal="true"]')) return;

		const target = e.target as HTMLElement | null;
		const tag = target?.tagName;
		if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target?.isContentEditable) {
			return;
		}
		const isInteractive = Boolean(
			target?.closest('button, a, [role="button"], [role="combobox"], [role="option"]')
		);

		if (e.key === 'Enter' && canSubmit && !isInteractive) {
			e.preventDefault();
			gameStore.submitGuess();
		} else if (e.key === 'Escape' && gameStore.selectedIds.length > 0 && !isInteractive) {
			e.preventDefault();
			gameStore.deselectAll();
		} else if (
			e.key.toLowerCase() === 's' &&
			!e.metaKey &&
			!e.ctrlKey &&
			!e.altKey &&
			!isInteractive
		) {
			e.preventDefault();
			gameStore.shuffleWords();
		}
	}
</script>

<svelte:window onkeydown={handleKeydown} />

{#if gs}
	<h1 class="sr-only">
		{gs.theme ? `Connections Puzzle: ${gs.theme}` : 'Connections Puzzle'}
	</h1>

	<GameMetadataBar gameState={gs} />

	{#if gs.true_connections.length > 0}
		<div class="mb-3">
			{#each gs.true_connections as conn, idx (`${conn.difficulty}:${conn.description}:${idx}`)}
				<SolvedConnectionBanner connection={conn} />
			{/each}
		</div>
	{/if}

	<div
		class="grid gap-2 {gameStore.shaking ? 'animate-shake' : ''}"
		style="grid-template-columns: repeat({gs.n_entries}, minmax(0, 1fr));"
	>
		{#each gameStore.shuffledWords as item (item.id)}
			<div animate:flip={{ duration: 280 }}>
				<WordTile
					{item}
					selected={gameStore.selectedIds.includes(item.id)}
					disabled={gameStore.submitting}
					onclick={() => gameStore.toggleWord(item.id)}
				/>
			</div>
		{/each}
	</div>

	<div class="mt-6 flex flex-col items-center gap-4">
		<div class="flex items-center gap-2.5 text-sm font-medium text-on-surface-variant">
			<span>Mistakes remaining</span>
			<span class="sr-only">{mistakesRemaining} of {gs.max_mistakes} mistakes remaining</span>
			<div class="flex items-center gap-1.5" aria-hidden="true">
				{#each Array.from({ length: gs.max_mistakes }, (_, i) => i) as idx (idx)}
					<span
						class="h-3.5 w-3.5 rounded-full transition-all duration-300 {idx < mistakesRemaining
							? 'scale-100 bg-primary'
							: 'scale-75 bg-surface-container-highest'}"
					></span>
				{/each}
			</div>
		</div>

		<div class="flex flex-wrap items-center justify-center gap-2">
			<button
				type="button"
				onclick={onExit}
				class="rounded-full border border-error/50 bg-surface-container-lowest px-4 py-2 text-sm font-semibold text-error transition-colors hover:bg-error-container hover:text-on-error-container focus-visible:ring-2 focus-visible:ring-primary focus-visible:outline-none cursor-pointer"
			>
				Exit
			</button>
			<button
				type="button"
				onclick={() => gameStore.shuffleWords()}
				disabled={gameStore.submitting}
				title="Shuffle (S)"
				class="inline-flex items-center gap-1.5 rounded-full border border-outline-variant bg-surface-container-lowest px-4 py-2 text-sm font-semibold text-on-surface transition-colors hover:bg-surface-container-high focus-visible:ring-2 focus-visible:ring-primary focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-40 cursor-pointer"
			>
				<Icon name="shuffle" class="h-4 w-4" />
				Shuffle
			</button>
			<button
				type="button"
				onclick={() => gameStore.deselectAll()}
				disabled={gameStore.selectedIds.length === 0 || gameStore.submitting}
				title="Deselect All (Esc)"
				class="rounded-full border border-outline-variant bg-surface-container-lowest px-4 py-2 text-sm font-semibold text-on-surface transition-colors hover:bg-surface-container-high focus-visible:ring-2 focus-visible:ring-primary focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-40 cursor-pointer"
			>
				Deselect
			</button>
			<button
				type="button"
				onclick={() => gameStore.submitGuess()}
				disabled={!canSubmit}
				class="inline-flex min-w-24 items-center justify-center gap-2 rounded-full bg-primary px-6 py-2 text-sm font-bold text-on-primary transition-all hover:brightness-105 focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 focus-visible:outline-none active:scale-95 disabled:cursor-not-allowed disabled:opacity-40 cursor-pointer"
			>
				{#if gameStore.submitting}
					<BrailleSpinner class="text-base text-on-primary" />
				{:else}
					Submit
				{/if}
			</button>
		</div>
	</div>
{/if}
