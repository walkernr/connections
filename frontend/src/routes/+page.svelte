<script lang="ts">
	import GameBoard from '#lib/components/GameBoard.svelte';
	import GameEndScreen from '#lib/components/GameEndScreen.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import { gameStore } from '#lib/state/game.svelte.ts';
	import { settingsState } from '#lib/state/settings.svelte.ts';
	import { formatModelName, formatThinkingLevel } from '#lib/utils/formatting.ts';

	async function handleGenerate() {
		await gameStore.startNewGame();
	}

	function handleExit() {
		gameStore.exitGame();
	}
</script>

<svelte:head>
	<title>Connections</title>
</svelte:head>

{#if gameStore.loading && !gameStore.gameState && !gameStore.generationError}
	<div
		class="flex flex-col items-center gap-4 rounded-[28px] border border-outline-variant/60 bg-surface-container-low px-6 py-14 text-center"
	>
		<span
			class="h-10 w-10 animate-spin rounded-full border-3 border-primary border-t-transparent"
		></span>
		<div>
			<p class="text-base font-semibold text-on-surface">{gameStore.loadingMessage}</p>
			{#if gameStore.loadingSubMessage}
				<p class="mt-1 text-sm text-on-surface-variant italic">
					{gameStore.loadingSubMessage}
				</p>
			{/if}
		</div>
	</div>
{:else if gameStore.generationError}
	<div
		class="flex flex-col items-center gap-4 rounded-[28px] bg-error-container p-6 text-center text-on-error-container"
	>
		<p class="text-sm font-semibold">{gameStore.generationError}</p>
		<div class="flex gap-2">
			<button
				type="button"
				onclick={() => (gameStore.generationError = '')}
				class="rounded-full border border-on-error-container/30 px-4 py-2 text-sm font-semibold cursor-pointer"
			>
				Dismiss
			</button>
			<button
				type="button"
				onclick={handleGenerate}
				class="rounded-full bg-error px-5 py-2 text-sm font-bold text-on-error cursor-pointer"
			>
				Try Again
			</button>
		</div>
	</div>
{:else if gameStore.gameState}
	{#if gameStore.gameState.won || gameStore.gameState.lost}
		<GameEndScreen onPlayAgain={handleGenerate} onExit={handleExit} />
	{:else}
		<GameBoard onExit={handleExit} />
	{/if}
{:else}
	<!-- Home / Generate Card -->
	<div class="flex flex-col gap-5">
		<!-- Active Generator Settings Strip (matches GameMetadataBar position) -->
		<button
			type="button"
			onclick={() => (settingsState.open = true)}
			title="Click to configure generator settings"
			class="flex flex-wrap items-center justify-center gap-1.5 rounded-3xl border border-outline-variant/60 bg-surface-container-low px-4 py-3.5 text-xs font-semibold text-on-surface-variant transition-colors hover:border-outline hover:bg-surface-container focus-visible:ring-2 focus-visible:ring-primary focus-visible:outline-none cursor-pointer"
		>
			<span class="rounded-lg bg-primary-container px-2.5 py-1 text-on-primary-container">
				{formatModelName(settingsState.modelName)}
			</span>
			<span class="rounded-lg bg-secondary-container px-2.5 py-1 text-on-secondary-container">
				Thinking: {formatThinkingLevel(settingsState.thinkingLevel)}
			</span>
			<span class="rounded-lg bg-surface-container-high px-2.5 py-1">
				Temp: {settingsState.temperature.toFixed(1)}
			</span>
			<span
				class="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 {settingsState.useGoogleSearch
					? 'bg-tertiary-container text-on-tertiary-container'
					: 'bg-surface-container-high opacity-75'}"
			>
				<Icon name="google" class="h-3.5 w-3.5" />
				Search: {settingsState.useGoogleSearch ? 'On' : 'Off'}
			</span>
		</button>

		<div
			class="rounded-[28px] border border-outline-variant/60 bg-surface-container-low p-6 text-center sm:p-8"
		>
			<div
				class="mx-auto mb-4 inline-flex items-center gap-1.5 rounded-full bg-primary-container px-3.5 py-1 text-xs font-bold tracking-wider text-on-primary-container uppercase"
			>
				<Icon name="sparkles" class="h-3.5 w-3.5" />
				AI Puzzle Master
			</div>

			<h1 class="text-2xl font-extrabold tracking-tight text-on-surface sm:text-3xl">
				Find the hidden threads
			</h1>
			<p class="mx-auto mt-2.5 max-w-sm text-sm text-on-surface-variant">
				Group 16 words into 4 clever categories before running out of mistakes.
			</p>

			<div class="mx-auto mt-6 max-w-sm text-left">
				<label
					for="home-theme-input"
					class="mb-1.5 block text-xs font-semibold tracking-wider text-on-surface-variant uppercase"
				>
					Puzzle Theme (Optional)
				</label>
				<input
					id="home-theme-input"
					type="text"
					maxlength={150}
					bind:value={settingsState.puzzleTheme}
					placeholder="e.g. Space Exploration, Cooking, Retro"
					onkeydown={(e) => {
						if (e.key === 'Enter') handleGenerate();
					}}
					class="w-full rounded-2xl border border-outline-variant bg-surface-container-lowest px-4 py-3 text-sm text-on-surface placeholder:text-on-surface-variant/80 focus:border-primary focus:ring-2 focus:ring-primary/25 focus:outline-none"
				/>
				<p class="mt-1.5 text-xs text-on-surface-variant">
					Leave empty for an unthemed puzzle with fresh creative sparks.
				</p>
			</div>

			<div class="mx-auto mt-6 flex max-w-sm flex-col gap-2.5 sm:flex-row">
				<a
					href="/archive"
					class="inline-flex flex-1 items-center justify-center gap-2 rounded-full border border-outline-variant bg-surface-container-lowest px-5 py-3 text-sm font-semibold text-on-surface no-underline transition-colors hover:bg-surface-container-high focus-visible:ring-2 focus-visible:ring-primary focus-visible:outline-none"
				>
					<Icon name="archive" class="h-4 w-4" />
					Browse Archive
				</a>
				<button
					type="button"
					onclick={handleGenerate}
					class="inline-flex flex-1 items-center justify-center gap-2 rounded-full bg-primary px-5 py-3 text-sm font-bold text-on-primary transition-all hover:brightness-105 focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 focus-visible:outline-none active:scale-95 cursor-pointer"
				>
					<Icon name="sparkles" class="h-4 w-4" />
					Generate Game
				</button>
			</div>
		</div>
	</div>
{/if}
