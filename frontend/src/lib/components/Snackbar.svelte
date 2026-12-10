<script lang="ts">
	import { fly } from 'svelte/transition';
	import { gameStore } from '#lib/state/game.svelte.ts';
</script>

<div
	role="status"
	aria-live="polite"
	aria-atomic="true"
	class="pointer-events-none fixed bottom-6 left-1/2 z-50 w-max max-w-[calc(100vw-2rem)] -translate-x-1/2"
>
	{#if gameStore.toastOpen}
		<div
			in:fly={{ y: 16, duration: 200 }}
			out:fly={{ y: 16, duration: 160 }}
			class="rounded-full bg-inverse-surface px-5 py-2.5 text-center text-sm font-semibold text-inverse-on-surface shadow-lg"
		>
			{gameStore.toastMessage}
		</div>
	{/if}
</div>
