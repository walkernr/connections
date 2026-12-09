<script lang="ts">
	import { fly } from 'svelte/transition';
	import type { TrueConnection } from '#lib/types.ts';
	import { difficultyClasses } from '#lib/utils/formatting.ts';

	let { connection }: { connection: TrueConnection } = $props();
	const toneClass = $derived(
		difficultyClasses[connection.difficulty.toLowerCase()] ||
			'bg-surface-container-highest text-on-surface'
	);
</script>

<div
	in:fly={{ y: -8, duration: 280 }}
	class="mb-2 rounded-2xl px-4 py-3.5 text-center shadow-xs ring-1 ring-inset ring-current/12 {toneClass}"
>
	<p class="text-sm font-extrabold tracking-wider uppercase">{connection.description}</p>
	<p class="mt-0.5 text-sm font-medium opacity-90">{connection.entries.join(', ')}</p>
</div>
