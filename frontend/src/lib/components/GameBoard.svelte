<script lang="ts">
	import { flip } from 'svelte/animate';
	import GameMetadataBar from '#lib/components/GameMetadataBar.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import SolvedConnectionBanner from '#lib/components/SolvedConnectionBanner.svelte';
	import WordTile from '#lib/components/WordTile.svelte';
	import { gameStore } from '#lib/state/game.svelte.ts';
	import { settingsState } from '#lib/state/settings.svelte.ts';

	let { onExit }: { onExit: () => void } = $props();

	const gs = $derived(gameStore.gameState);
	const mistakesRemaining = $derived(gs ? Math.max(0, gs.max_mistakes - gs.mistakes) : 0);
	const canSubmit = $derived(
		Boolean(gs && gameStore.selectedIds.length === gs.n_entries && !gameStore.submitting)
	);

	function handleKeydown(e: KeyboardEvent) {
		if (!gs || gs.won || gs.lost || settingsState.open) return;
		const tag = (e.target as HTMLElement | null)?.tagName;
		if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;

		if (e.key === 'Enter' && canSubmit) {
			e.preventDefault();
			gameStore.submitGuess();
		} else if (e.key === 'Escape' && gameStore.selectedIds.length > 0) {
			e.preventDefault();
			gameStore.deselectAll();
		} else if (e.key.toLowerCase() === 's' && !e.metaKey && !e.ctrlKey && !e.altKey) {
			e.preventDefault();
			gameStore.shuffleWords();
		}
	}
</script>

<svelte:window onkeydown={handleKeydown} />

{#if gs}
	<GameMetadataBar gameState={gs} />

	{#if gs.true_connections.length > 0}
		<div class="mb-3">
			{#each gs.true_connections as conn (conn.description)}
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
					onclick={() => gameStore.toggleWord(item.id)}
				/>
			</div>
		{/each}
	</div>

	<div class="mt-6 flex flex-col items-center gap-4">
		<div class="flex items-center gap-2.5 text-sm font-medium text-on-surface-variant">
			<span>Mistakes remaining</span>
			<div class="flex items-center gap-1.5" aria-label="{mistakesRemaining} mistakes remaining">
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
				class="rounded-full border border-error/50 bg-surface-container-lowest px-4 py-2 text-sm font-semibold text-error transition-colors hover:bg-error-container hover:text-on-error-container cursor-pointer"
			>
				Exit
			</button>
			<button
				type="button"
				onclick={() => gameStore.shuffleWords()}
				title="Shuffle (S)"
				class="inline-flex items-center gap-1.5 rounded-full border border-outline-variant bg-surface-container-lowest px-4 py-2 text-sm font-semibold text-on-surface transition-colors hover:bg-surface-container-high cursor-pointer"
			>
				<Icon name="shuffle" class="h-4 w-4" />
				Shuffle
			</button>
			<button
				type="button"
				onclick={() => gameStore.deselectAll()}
				disabled={gameStore.selectedIds.length === 0}
				title="Deselect All (Esc)"
				class="rounded-full border border-outline-variant bg-surface-container-lowest px-4 py-2 text-sm font-semibold text-on-surface transition-colors hover:bg-surface-container-high disabled:cursor-not-allowed disabled:opacity-40 cursor-pointer"
			>
				Deselect
			</button>
			<button
				type="button"
				onclick={() => gameStore.submitGuess()}
				disabled={!canSubmit}
				class="inline-flex min-w-24 items-center justify-center gap-2 rounded-full bg-primary px-6 py-2 text-sm font-bold text-on-primary transition-all hover:brightness-105 active:scale-95 disabled:cursor-not-allowed disabled:opacity-40 cursor-pointer"
			>
				{#if gameStore.submitting}
					<span
						class="h-4 w-4 animate-spin rounded-full border-2 border-on-primary border-t-transparent"
					></span>
				{:else}
					Submit
				{/if}
			</button>
		</div>
	</div>
{/if}
