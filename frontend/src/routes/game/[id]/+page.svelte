<script lang="ts">
	import { untrack } from 'svelte';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import GameBoard from '#lib/components/GameBoard.svelte';
	import GameEndScreen from '#lib/components/GameEndScreen.svelte';
	import PuzzleLoadingCard from '#lib/components/PuzzleLoadingCard.svelte';
	import { gameStore } from '#lib/state/game.svelte.ts';

	const gameId = $derived(page.params.id ?? '');
	const showingError = $derived(
		Boolean(gameStore.loadError && (!gameStore.failedGameId || gameStore.failedGameId === gameId))
	);
	const pageTitle = $derived(
		gameStore.gameState?.theme
			? `${gameStore.gameState.theme} — Connections`
			: 'Play — Connections'
	);

	$effect(() => {
		const id = gameId;
		if (id) {
			untrack(() => {
				void gameStore.loadGame(id);
			});
		}
	});

	async function handlePlayAgain() {
		await gameStore.startNewGame();
	}

	async function handleExit() {
		gameStore.exitGame();
		await goto('/');
	}
</script>

<svelte:head>
	<title>{pageTitle}</title>
</svelte:head>

{#if gameStore.loading && !gameStore.gameState}
	<PuzzleLoadingCard
		title={gameStore.loadingMessage}
		status={gameStore.loadingSubMessage || 'Loading puzzle'}
	/>
{:else if showingError}
	<div
		class="flex flex-col items-center gap-4 rounded-[28px] bg-error-container p-6 text-center text-on-error-container"
	>
		<h1 class="text-lg font-bold">Could not load puzzle</h1>
		<p class="text-sm font-medium">{gameStore.loadError}</p>
		<div class="flex gap-2">
			<a
				href="/archive"
				onclick={() => gameStore.exitGame()}
				class="rounded-full border border-on-error-container/30 px-4 py-2 text-sm font-semibold text-on-error-container no-underline"
			>
				Back to Archive
			</a>
			<button
				type="button"
				onclick={() => gameId && gameStore.loadGame(gameId)}
				class="rounded-full bg-error px-5 py-2 text-sm font-bold text-on-error cursor-pointer"
			>
				Retry
			</button>
		</div>
	</div>
{:else if gameStore.gameState}
	{#if gameStore.gameState.won || gameStore.gameState.lost}
		<GameEndScreen onPlayAgain={handlePlayAgain} onExit={handleExit} />
	{:else}
		<GameBoard onExit={handleExit} />
	{/if}
{/if}
