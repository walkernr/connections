<script module lang="ts">
	export interface SelectOption {
		value: string;
		label: string;
	}
</script>

<script lang="ts">
	import { fly } from 'svelte/transition';
	import Icon from '#lib/components/Icon.svelte';

	let {
		options,
		value,
		onchange,
		id,
		ariaLabel,
		pill = false,
		class: className = ''
	}: {
		options: SelectOption[];
		value: string;
		onchange: (value: string) => void;
		id?: string;
		ariaLabel?: string;
		pill?: boolean;
		class?: string;
	} = $props();

	const uid = $props.id();
	let open = $state(false);
	let activeIndex = $state(0);
	let containerEl = $state<HTMLDivElement | null>(null);
	let triggerEl = $state<HTMLButtonElement | null>(null);
	let listboxEl = $state<HTMLDivElement | null>(null);

	const listboxId = $derived(`${id ?? uid}-listbox`);
	const optionId = (idx: number) => `${id ?? uid}-option-${idx}`;
	const activeDescendant = $derived(
		open && options.length > 0 && activeIndex >= 0 && activeIndex < options.length
			? optionId(activeIndex)
			: undefined
	);
	const selectedOption = $derived(options.find((opt) => opt.value === value) ?? options[0]);

	function scrollActiveIntoView(idx: number) {
		if (!listboxEl) return;
		const el = listboxEl.querySelector<HTMLElement>(`#${CSS.escape(optionId(idx))}`);
		el?.scrollIntoView({ block: 'nearest' });
	}

	function toggleMenu() {
		if (options.length === 0) return;
		if (open) {
			open = false;
			return;
		}
		const idx = options.findIndex((opt) => opt.value === value);
		activeIndex = idx >= 0 ? idx : 0;
		open = true;
	}

	function selectOption(optValue: string) {
		onchange(optValue);
		open = false;
		triggerEl?.focus();
	}

	function handleWindowClick(e: MouseEvent) {
		if (open && containerEl && !containerEl.contains(e.target as Node)) {
			open = false;
		}
	}

	function handleKeydown(e: KeyboardEvent) {
		if (options.length === 0) return;
		if (!open) {
			if (e.key === 'ArrowDown' || e.key === 'ArrowUp' || e.key === 'Enter' || e.key === ' ') {
				e.preventDefault();
				toggleMenu();
			}
			return;
		}

		if (e.key === 'Escape') {
			e.preventDefault();
			e.stopPropagation();
			open = false;
			triggerEl?.focus();
		} else if (e.key === 'ArrowDown') {
			e.preventDefault();
			activeIndex = (activeIndex + 1) % options.length;
			scrollActiveIntoView(activeIndex);
		} else if (e.key === 'ArrowUp') {
			e.preventDefault();
			activeIndex = (activeIndex - 1 + options.length) % options.length;
			scrollActiveIntoView(activeIndex);
		} else if (e.key === 'Home') {
			e.preventDefault();
			activeIndex = 0;
			scrollActiveIntoView(activeIndex);
		} else if (e.key === 'End') {
			e.preventDefault();
			activeIndex = options.length - 1;
			scrollActiveIntoView(activeIndex);
		} else if (e.key === 'Enter' || e.key === ' ') {
			e.preventDefault();
			const chosen = options[activeIndex];
			if (chosen) selectOption(chosen.value);
		} else if (e.key === 'Tab') {
			open = false;
		}
	}
</script>

<svelte:window onclick={handleWindowClick} />

<div bind:this={containerEl} class="relative {className}">
	<button
		bind:this={triggerEl}
		{id}
		type="button"
		role="combobox"
		aria-label={ariaLabel}
		aria-controls={listboxId}
		aria-haspopup="listbox"
		aria-expanded={open}
		aria-activedescendant={activeDescendant}
		onclick={toggleMenu}
		onkeydown={handleKeydown}
		class="flex w-full items-center justify-between gap-2 border bg-surface-container-lowest text-left text-sm font-medium text-on-surface transition-colors focus:border-primary focus:ring-2 focus:ring-primary/25 focus:outline-none cursor-pointer {pill
			? 'rounded-full px-4 py-2'
			: 'rounded-2xl px-3.5 py-2.5'} {open
			? 'border-primary'
			: 'border-outline-variant hover:border-outline'}"
	>
		<span class="truncate">{selectedOption?.label ?? ''}</span>
		<Icon
			name="chevron-down"
			class="h-4 w-4 shrink-0 text-on-surface-variant transition-transform duration-150 {open
				? 'rotate-180 text-primary'
				: ''}"
		/>
	</button>

	{#if open}
		<div
			bind:this={listboxEl}
			id={listboxId}
			in:fly={{ y: -4, duration: 130 }}
			out:fly={{ y: -4, duration: 100 }}
			role="listbox"
			aria-label={ariaLabel}
			class="absolute right-0 left-0 z-30 mt-1.5 max-h-60 overflow-y-auto rounded-2xl border border-outline-variant bg-surface-container-low p-1.5 shadow-xl"
		>
			{#each options as opt, idx (opt.value)}
				{@const selected = opt.value === value}
				{@const highlighted = idx === activeIndex}
				<button
					id={optionId(idx)}
					type="button"
					tabindex="-1"
					role="option"
					aria-selected={selected}
					onclick={() => selectOption(opt.value)}
					onkeydown={handleKeydown}
					onmouseenter={() => (activeIndex = idx)}
					class="flex w-full items-center justify-between gap-2 rounded-xl px-3 py-2 text-left text-sm font-medium transition-colors cursor-pointer {selected
						? 'bg-secondary-container text-on-secondary-container font-semibold'
						: highlighted
							? 'bg-surface-container-high text-on-surface'
							: 'text-on-surface hover:bg-surface-container-high'}"
				>
					<span class="truncate">{opt.label}</span>
					{#if selected}
						<Icon name="check" class="h-4 w-4 shrink-0" />
					{/if}
				</button>
			{/each}
		</div>
	{/if}
</div>
