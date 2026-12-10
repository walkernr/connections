<script lang="ts">
	import Icon from '#lib/components/Icon.svelte';
	import { PALETTE_OPTIONS, themeState } from '#lib/state/theme.svelte.ts';

	let open = $state(false);
	let wrapperEl = $state<HTMLDivElement | null>(null);
	let triggerEl = $state<HTMLButtonElement | null>(null);

	function handleWindowClick(e: MouseEvent) {
		const target = e.target as HTMLElement | null;
		if (!target?.closest('[data-theme-picker]')) {
			open = false;
		}
	}

	function handleKeydown(e: KeyboardEvent) {
		if (open && e.key === 'Escape') {
			e.preventDefault();
			e.stopPropagation();
			open = false;
			triggerEl?.focus();
		}
	}

	function handleFocusOut(e: FocusEvent) {
		if (!open || !wrapperEl) return;
		const next = e.relatedTarget as Node | null;
		if (next && !wrapperEl.contains(next)) {
			open = false;
		}
	}
</script>

<svelte:window onclick={handleWindowClick} onkeydown={handleKeydown} />

<div bind:this={wrapperEl} data-theme-picker onfocusout={handleFocusOut}>
	<button
		bind:this={triggerEl}
		type="button"
		onclick={() => (open = !open)}
		aria-label="Choose Material You theme"
		aria-haspopup="true"
		aria-expanded={open}
		title="Appearance & Palette"
		class="inline-flex h-9 w-9 items-center justify-center rounded-full text-on-surface-variant transition-colors hover:bg-surface-container-high hover:text-on-surface focus-visible:ring-2 focus-visible:ring-primary focus-visible:outline-none sm:h-10 sm:w-10 cursor-pointer"
	>
		<Icon name="palette" class="h-5 w-5" />
	</button>

	{#if open}
		<div
			class="absolute right-0 top-11 z-40 w-64 rounded-3xl border border-outline-variant bg-surface-container-high p-3.5 shadow-xl sm:top-12"
		>
			<div class="mb-3 flex items-center justify-between px-1">
				<span class="text-xs font-semibold tracking-wider text-on-surface-variant uppercase">
					Appearance
				</span>
				<button
					type="button"
					onclick={() => themeState.toggleMode()}
					aria-label="Switch to {themeState.mode === 'dark' ? 'light' : 'dark'} mode"
					class="inline-flex items-center gap-1.5 rounded-full bg-surface-container-highest px-3 py-1 text-xs font-semibold text-on-surface transition-colors hover:bg-secondary-container hover:text-on-secondary-container focus-visible:ring-2 focus-visible:ring-primary focus-visible:outline-none cursor-pointer"
				>
					<Icon name={themeState.mode === 'dark' ? 'sun' : 'moon'} class="h-3.5 w-3.5" />
					{themeState.mode === 'dark' ? 'Light' : 'Dark'}
				</button>
			</div>

			<div class="grid grid-cols-1 gap-1.5" role="group" aria-label="Color palette">
				{#each PALETTE_OPTIONS as p (p.id)}
					{@const active = themeState.palette === p.id}
					<button
						type="button"
						aria-pressed={active}
						onclick={() => themeState.setPalette(p.id)}
						class="flex items-center gap-3 rounded-2xl px-3 py-2 text-left transition-colors focus-visible:ring-2 focus-visible:ring-primary focus-visible:outline-none cursor-pointer {active
							? 'bg-secondary-container text-on-secondary-container'
							: 'text-on-surface hover:bg-surface-container-highest'}"
					>
						<span
							class="flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-outline-variant"
							style="background: linear-gradient(135deg, {themeState.mode === 'dark'
								? p.swatchDark
								: p.swatchLight} 55%, {p.surfaceDark} 55%);"
						></span>
						<span class="min-w-0 flex-1">
							<span class="block text-sm font-semibold leading-tight">{p.label}</span>
							<span class="block truncate text-[11px] opacity-75">{p.subtitle}</span>
						</span>
						{#if active}
							<Icon name="check" class="h-4 w-4 shrink-0" />
						{/if}
					</button>
				{/each}
			</div>
		</div>
	{/if}
</div>
