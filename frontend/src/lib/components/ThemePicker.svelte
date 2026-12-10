<script lang="ts">
	import Icon from '#lib/components/Icon.svelte';
	import { PALETTE_OPTIONS, themeState } from '#lib/state/theme.svelte.ts';

	let open = $state(false);

	function handleWindowClick(e: MouseEvent) {
		const target = e.target as HTMLElement | null;
		if (!target?.closest('[data-theme-picker]')) {
			open = false;
		}
	}
</script>

<svelte:window onclick={handleWindowClick} />

<div class="relative" data-theme-picker>
	<button
		type="button"
		onclick={() => (open = !open)}
		aria-label="Choose Material You theme"
		title="Appearance & Palette"
		class="inline-flex h-9 w-9 items-center justify-center rounded-full text-on-surface-variant transition-colors hover:bg-surface-container-high hover:text-on-surface sm:h-10 sm:w-10 cursor-pointer"
	>
		<Icon name="palette" class="h-5 w-5" />
	</button>

	{#if open}
		<div
			class="absolute -right-12 top-12 z-40 w-64 rounded-3xl border border-outline-variant bg-surface-container-high p-3.5 shadow-xl sm:right-0"
		>
			<div class="mb-3 flex items-center justify-between px-1">
				<span class="text-xs font-semibold tracking-wider text-on-surface-variant uppercase">
					Appearance
				</span>
				<button
					type="button"
					onclick={() => themeState.toggleMode()}
					class="inline-flex items-center gap-1.5 rounded-full bg-surface-container-highest px-3 py-1 text-xs font-semibold text-on-surface transition-colors hover:bg-secondary-container hover:text-on-secondary-container cursor-pointer"
				>
					<Icon name={themeState.mode === 'dark' ? 'sun' : 'moon'} class="h-3.5 w-3.5" />
					{themeState.mode === 'dark' ? 'Light' : 'Dark'}
				</button>
			</div>

			<div class="grid grid-cols-1 gap-1.5">
				{#each PALETTE_OPTIONS as p (p.id)}
					{@const active = themeState.palette === p.id}
					<button
						type="button"
						onclick={() => themeState.setPalette(p.id)}
						class="flex items-center gap-3 rounded-2xl px-3 py-2 text-left transition-colors cursor-pointer {active
							? 'bg-secondary-container text-on-secondary-container'
							: 'text-on-surface hover:bg-surface-container-highest'}"
					>
						<span
							class="flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-outline-variant"
							style="background: linear-gradient(135deg, {themeState.mode === 'dark'
								? p.swatchDark
								: p.swatchLight} 55%, {p.surfaceDark} 55%);"
						>
							{#if active}
								<Icon name="check" class="h-3.5 w-3.5 text-surface" />
							{/if}
						</span>
						<span class="min-w-0 flex-1">
							<span class="block text-sm font-semibold leading-tight">{p.label}</span>
							<span class="block truncate text-[11px] opacity-75">{p.subtitle}</span>
						</span>
					</button>
				{/each}
			</div>
		</div>
	{/if}
</div>
