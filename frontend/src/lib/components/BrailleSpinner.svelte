<script lang="ts">
	import { onMount } from 'svelte';

	const FRAMES = ['⠋', '⠙', '⠹', '⠸', '⠼', '⠴', '⠦', '⠧', '⠇', '⠏'] as const;

	interface Props {
		class?: string;
		intervalMs?: number;
	}

	let { class: className = '', intervalMs = 75 }: Props = $props();

	let frame = $state(0);

	onMount(() => {
		const id = window.setInterval(() => {
			frame = (frame + 1) % FRAMES.length;
		}, intervalMs);

		return () => window.clearInterval(id);
	});
</script>

<span
	aria-hidden="true"
	class="inline-flex w-[1ch] shrink-0 items-center justify-center font-mono leading-none select-none {className}"
>
	{FRAMES[frame]}
</span>
