<script lang="ts">
	import { fly, slide } from 'svelte/transition';
	import Icon from '#lib/components/Icon.svelte';
	import type { TrueConnection } from '#lib/types.ts';
	import { difficultyClasses } from '#lib/utils/formatting.ts';

	let { connection }: { connection: TrueConnection } = $props();
	let expanded = $state(false);

	const toneClass = $derived(
		difficultyClasses[connection.difficulty.toLowerCase()] ||
			'bg-surface-container-highest text-on-surface'
	);
	const explanation = $derived(connection.explanation?.trim() || '');
</script>

{#if explanation}
	<button
		type="button"
		in:fly={{ y: -8, duration: 280 }}
		aria-expanded={expanded}
		onclick={() => (expanded = !expanded)}
		title={expanded ? 'Hide explanation' : 'Show explanation'}
		class="relative mb-2 block w-full rounded-2xl px-4 py-3.5 text-center shadow-xs ring-1 ring-inset ring-current/12 transition-all hover:brightness-[1.03] focus-visible:ring-2 focus-visible:ring-primary focus-visible:outline-none cursor-pointer {toneClass}"
	>
		<span
			aria-hidden="true"
			class="pointer-events-none absolute top-3.5 right-3.5 inline-flex h-5 w-5 items-center justify-center opacity-65 transition-transform duration-200 {expanded
				? 'rotate-180 opacity-95'
				: ''}"
		>
			<Icon name="chevron-down" class="h-4 w-4" />
		</span>
		<span class="block px-6 text-sm font-extrabold tracking-wider uppercase">
			{connection.description}
		</span>
		<span class="mt-0.5 block text-sm font-medium opacity-90">
			{connection.entries.join(', ')}
		</span>
		{#if expanded}
			<span
				transition:slide={{ duration: 180 }}
				class="mt-2.5 block border-t border-current/15 pt-2.5 text-xs leading-relaxed font-medium opacity-90"
			>
				{explanation}
			</span>
		{/if}
	</button>
{:else}
	<div
		in:fly={{ y: -8, duration: 280 }}
		class="mb-2 rounded-2xl px-4 py-3.5 text-center shadow-xs ring-1 ring-inset ring-current/12 {toneClass}"
	>
		<p class="text-sm font-extrabold tracking-wider uppercase">{connection.description}</p>
		<p class="mt-0.5 text-sm font-medium opacity-90">{connection.entries.join(', ')}</p>
	</div>
{/if}
