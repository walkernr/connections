<script lang="ts">
	import BrailleSpinner from '#lib/components/BrailleSpinner.svelte';

	interface Props {
		title?: string;
		status: string;
	}

	let { title = '', status }: Props = $props();
</script>

<div
	role="status"
	aria-live="polite"
	class="flex flex-col items-center justify-center gap-2 rounded-[28px] border border-outline-variant/60 bg-surface-container-low px-6 py-14 text-center"
>
	{#if title}
		<p class="text-base font-semibold text-on-surface">{title}</p>
	{/if}
	<p class="inline-flex items-center gap-2 text-sm font-medium text-on-surface-variant">
		<BrailleSpinner class="text-base text-primary" />
		<span>{status}</span>
	</p>
</div>
