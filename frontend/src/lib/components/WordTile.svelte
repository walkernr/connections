<script lang="ts">
	import type { WordItem } from '#lib/types.ts';

	let {
		item,
		selected = false,
		onclick
	}: {
		item: WordItem;
		selected?: boolean;
		onclick: () => void;
	} = $props();

	let containerEl = $state<HTMLButtonElement | null>(null);
	let textEl = $state<HTMLSpanElement | null>(null);

	$effect(() => {
		const word = item.word;
		if (!containerEl || !textEl || !word) return;

		const baseline = 15;
		textEl.style.fontSize = `${baseline}px`;
		const available = containerEl.clientWidth - 16;
		const measured = textEl.scrollWidth;
		if (available > 0 && measured > available) {
			const scaled = Math.max((baseline * available) / measured, 9);
			textEl.style.fontSize = `${scaled}px`;
		}
	});
</script>

<button
	bind:this={containerEl}
	type="button"
	{onclick}
	aria-pressed={selected}
	class="flex aspect-[2/1] w-full select-none items-center justify-center overflow-hidden rounded-2xl border px-2 text-center font-bold tracking-wide uppercase transition-all duration-150 active:scale-95 cursor-pointer {selected
		? 'scale-[1.03] border-primary bg-primary text-on-primary shadow-sm'
		: 'border-outline-variant/60 bg-surface-container-low text-on-surface hover:border-outline hover:bg-surface-container-high'}"
>
	<span bind:this={textEl} class="whitespace-nowrap leading-none transition-[font-size] duration-100">
		{item.word}
	</span>
</button>
