<script lang="ts">
	import { fly } from 'svelte/transition';
	import { gameStore } from '#lib/state/game.svelte.ts';
</script>

{#if gameStore.toastOpen}
	<div
		in:fly={{ y: 16, duration: 200 }}
		out:fly={{ y: 16, duration: 160 }}
		role="status"
		aria-live="polite"
		class="pointer-events-none fixed bottom-6 left-1/2 z-50 -translate-x-1/2"
	>
		<div
			class="rounded-full bg-inverse-surface px-5 py-2.5 text-sm font-semibold text-inverse-on-surface shadow-lg"
		>
			{gameStore.toastMessage}
		</div>
	</div>
{/if}
