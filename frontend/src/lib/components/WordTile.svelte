<script lang="ts">
	import type { WordItem } from '#lib/types.ts';

	let {
		item,
		selected = false,
		disabled = false,
		onclick
	}: {
		item: WordItem;
		selected?: boolean;
		disabled?: boolean;
		onclick: () => void;
	} = $props();

	let containerEl = $state<HTMLButtonElement | null>(null);
	let textEl = $state<HTMLSpanElement | null>(null);
	let wrapped = $state(false);

	function fitText() {
		if (!containerEl || !textEl) return;
		const baseline = 15;
		const minSingleLine = 11;
		wrapped = false;
		textEl.style.whiteSpace = 'nowrap';
		textEl.style.fontSize = `${baseline}px`;

		const available = containerEl.clientWidth - 14;
		if (available <= 0) return;
		const measured = textEl.scrollWidth;
		if (measured <= available) return;

		const scaled = (baseline * available) / measured;
		if (scaled >= minSingleLine) {
			textEl.style.fontSize = `${scaled}px`;
			return;
		}

		// Allow clean 2-line wrap for multi-word clues on narrow mobile screens
		if (item.word.includes(' ') || item.word.includes('-')) {
			wrapped = true;
			textEl.style.whiteSpace = 'normal';
			textEl.style.fontSize = '11px';
			if (textEl.scrollWidth > available) {
				const wrapScaled = Math.max((11 * available) / textEl.scrollWidth, 9.5);
				textEl.style.fontSize = `${wrapScaled}px`;
			}
		} else {
			textEl.style.fontSize = `${Math.max(scaled, 9.5)}px`;
		}
	}

	$effect(() => {
		const word = item.word;
		if (!containerEl || !textEl || !word) return;

		fitText();

		const observer =
			typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => fitText()) : null;
		observer?.observe(containerEl);

		let cancelled = false;
		if (typeof document !== 'undefined' && document.fonts?.ready) {
			void document.fonts.ready.then(() => {
				if (!cancelled) fitText();
			});
		}

		return () => {
			cancelled = true;
			observer?.disconnect();
		};
	});
</script>

<button
	bind:this={containerEl}
	type="button"
	{disabled}
	{onclick}
	aria-pressed={selected}
	class="flex min-h-12 w-full select-none items-center justify-center overflow-hidden rounded-2xl border px-1.5 py-1 text-center font-bold tracking-wide uppercase transition-all duration-150 focus-visible:ring-2 focus-visible:ring-primary focus-visible:outline-none active:scale-95 disabled:cursor-not-allowed disabled:opacity-60 sm:aspect-[2/1] sm:px-2 cursor-pointer {selected
		? 'scale-[1.03] border-primary bg-primary text-on-primary shadow-sm'
		: 'border-outline-variant/60 bg-surface-container-low text-on-surface hover:border-outline hover:bg-surface-container-high'}"
>
	<span
		bind:this={textEl}
		class="transition-[font-size] duration-100 {wrapped
			? 'line-clamp-2 leading-tight break-words'
			: 'whitespace-nowrap leading-none'}"
	>
		{item.word}
	</span>
</button>
