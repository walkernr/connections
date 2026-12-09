<script lang="ts">
	import Icon from '#lib/components/Icon.svelte';
	import type { GameState } from '#lib/types.ts';
	import { formatModelName, formatThinkingLevel } from '#lib/utils/formatting.ts';

	let { gameState }: { gameState: GameState } = $props();
	const searchOn = $derived(gameState.use_google_search ?? false);
</script>

<div
	class="mb-5 flex flex-col items-center gap-2.5 rounded-3xl border border-outline-variant/60 bg-surface-container-low px-4 py-3.5"
>
	{#if gameState.theme}
		<div
			class="inline-flex items-center gap-1.5 rounded-full bg-tertiary-container px-3.5 py-1 text-xs font-bold tracking-wider text-on-tertiary-container uppercase"
		>
			<Icon name="sparkles" class="h-3.5 w-3.5" />
			<span>Theme: {gameState.theme}</span>
		</div>
	{/if}

	<div class="flex flex-wrap items-center justify-center gap-1.5">
		<span
			class="rounded-lg bg-primary-container px-2.5 py-1 text-xs font-semibold text-on-primary-container"
		>
			{formatModelName(gameState.model_name)}
		</span>
		<span
			class="rounded-lg bg-secondary-container px-2.5 py-1 text-xs font-semibold text-on-secondary-container"
		>
			Thinking: {formatThinkingLevel(gameState.model_thinking_level)}
		</span>
		<span
			class="rounded-lg bg-surface-container-high px-2.5 py-1 text-xs font-semibold text-on-surface-variant"
		>
			Temp: {gameState.model_generation_temperature}
		</span>
		<span
			class="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-semibold {searchOn
				? 'bg-tertiary-container text-on-tertiary-container'
				: 'bg-surface-container-high text-on-surface-variant opacity-75'}"
		>
			<Icon name="google" class="h-3.5 w-3.5" />
			{searchOn ? 'Search: On' : 'Search: Off'}
		</span>
	</div>
</div>
