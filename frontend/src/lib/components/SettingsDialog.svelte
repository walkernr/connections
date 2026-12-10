<script lang="ts">
	import { fade, scale } from 'svelte/transition';
	import Icon from '#lib/components/Icon.svelte';
	import SelectMenu, { type SelectOption } from '#lib/components/SelectMenu.svelte';
	import { settingsState, type ThinkingLevelOption } from '#lib/state/settings.svelte.ts';
	import { MODEL_OPTIONS } from '#lib/utils/formatting.ts';
	import { focusTrap } from '#lib/utils/modal.ts';

	const modelOptions: SelectOption[] = MODEL_OPTIONS.map((m) => ({
		value: m.value,
		label: m.label
	}));

	const thinkingOptions: { value: ThinkingLevelOption; label: string }[] = [
		{ value: 'LOW', label: 'Low' },
		{ value: 'MEDIUM', label: 'Medium' },
		{ value: 'HIGH', label: 'High' },
		{ value: 'XHIGH', label: 'Extra High' }
	];

	function handleKeydown(e: KeyboardEvent) {
		if (settingsState.open && e.key === 'Escape') {
			settingsState.open = false;
		}
	}

	function handleBackdropClick(e: MouseEvent) {
		if (e.target === e.currentTarget) {
			settingsState.open = false;
		}
	}
</script>

<svelte:window onkeydown={handleKeydown} />

{#if settingsState.open}
	<div
		role="presentation"
		in:fade={{ duration: 150 }}
		out:fade={{ duration: 120 }}
		onclick={handleBackdropClick}
		class="fixed inset-0 z-50 flex items-center justify-center bg-black/55 p-4 backdrop-blur-xs"
	>
		<div
			use:focusTrap
			tabindex="-1"
			role="dialog"
			aria-modal="true"
			aria-labelledby="settings-dialog-title"
			in:scale={{ start: 0.95, duration: 180 }}
			out:scale={{ start: 0.96, duration: 130 }}
			class="relative z-10 max-h-[90vh] w-full max-w-md overflow-y-auto rounded-[28px] border border-outline-variant bg-surface-container-high p-6 text-on-surface shadow-2xl focus:outline-none"
		>
			<div class="mb-5 flex items-center justify-between">
				<h2 id="settings-dialog-title" class="text-xl font-bold">Game Settings</h2>
				<button
					type="button"
					onclick={() => (settingsState.open = false)}
					aria-label="Close settings"
					class="inline-flex h-9 w-9 items-center justify-center rounded-full text-on-surface-variant transition-colors hover:bg-surface-container-highest hover:text-on-surface focus-visible:ring-2 focus-visible:ring-primary focus-visible:outline-none cursor-pointer"
				>
					<Icon name="close" class="h-5 w-5" />
				</button>
			</div>

			<div class="space-y-5">
				<!-- Theme -->
				<div>
					<label
						for="settings-theme"
						class="mb-1.5 block text-xs font-semibold tracking-wider text-on-surface-variant uppercase"
					>
						Puzzle Theme (Optional)
					</label>
					<input
						id="settings-theme"
						type="text"
						maxlength={150}
						bind:value={settingsState.puzzleTheme}
						placeholder="e.g. Space, Movies, Cooking"
						class="w-full rounded-2xl border border-outline-variant bg-surface-container-lowest px-3.5 py-2.5 text-sm text-on-surface placeholder:text-on-surface-variant/80 focus:border-primary focus:ring-2 focus:ring-primary/25 focus:outline-none"
					/>
					<p class="mt-1 text-xs text-on-surface-variant">
						Orient puzzle around a custom theme
					</p>
				</div>

				<!-- Model -->
				<div>
					<label
						for="settings-model"
						class="mb-1.5 block text-xs font-semibold tracking-wider text-on-surface-variant uppercase"
					>
						Model
					</label>
					<SelectMenu
						id="settings-model"
						ariaLabel="Model"
						options={modelOptions}
						value={settingsState.modelName}
						onchange={(val) => settingsState.setModelName(val)}
					/>
				</div>

				<!-- Thinking Level M3 Segmented Buttons -->
				<div>
					<span
						id="settings-thinking-label"
						class="mb-2 block text-xs font-semibold tracking-wider text-on-surface-variant uppercase"
					>
						Thinking Level
					</span>
					<div
						class="flex flex-wrap gap-1.5"
						role="group"
						aria-labelledby="settings-thinking-label"
					>
						{#each thinkingOptions as opt (opt.value)}
							{#if opt.value !== 'XHIGH' || settingsState.allowsXHigh}
								{@const active = settingsState.thinkingLevel === opt.value}
								<button
									type="button"
									aria-pressed={active}
									onclick={() => settingsState.setThinkingLevel(opt.value)}
									class="inline-flex items-center gap-1.5 rounded-full border px-3.5 py-1.5 text-xs font-semibold transition-colors focus-visible:ring-2 focus-visible:ring-primary focus-visible:outline-none cursor-pointer {active
										? 'border-secondary-container bg-secondary-container text-on-secondary-container'
										: 'border-outline-variant bg-surface-container-lowest text-on-surface-variant hover:bg-surface-container-highest hover:text-on-surface'}"
								>
									{#if active}
										<Icon name="check" class="h-3.5 w-3.5" />
									{/if}
									{opt.label}
								</button>
							{/if}
						{/each}
					</div>
				</div>

				<!-- Temperature -->
				<div>
					<div class="mb-2 flex items-center justify-between text-xs font-semibold">
						<label
							for="settings-temperature"
							class="tracking-wider text-on-surface-variant uppercase"
						>
							Temperature
						</label>
						<span class="rounded-full bg-surface-container-highest px-2.5 py-0.5 text-on-surface">
							{settingsState.temperature.toFixed(1)}
						</span>
					</div>
					<input
						id="settings-temperature"
						type="range"
						min="0"
						max="2"
						step="0.1"
						value={settingsState.temperature}
						oninput={(e) =>
							settingsState.setTemperature(parseFloat((e.currentTarget as HTMLInputElement).value))}
						class="m3-slider w-full"
					/>
				</div>

				<!-- Google Search M3 Switch -->
				<div
					class="flex items-center justify-between rounded-2xl bg-surface-container px-4 py-3"
				>
					<div class="flex items-center gap-2.5">
						<Icon
							name="google"
							class="h-5 w-5 {settingsState.useGoogleSearch
								? 'text-primary'
								: 'text-on-surface-variant'}"
						/>
						<div>
							<p class="text-sm font-semibold">Use Google Search</p>
							<p class="text-xs text-on-surface-variant">Ground niche & current-event themes</p>
						</div>
					</div>
					<button
						type="button"
						role="switch"
						aria-checked={settingsState.useGoogleSearch}
						aria-label="Toggle Google Search"
						onclick={() => settingsState.setUseGoogleSearch(!settingsState.useGoogleSearch)}
						class="relative inline-flex h-7 w-12 shrink-0 items-center rounded-full border-2 transition-colors focus-visible:ring-2 focus-visible:ring-primary focus-visible:outline-none cursor-pointer {settingsState.useGoogleSearch
							? 'border-primary bg-primary'
							: 'border-outline bg-surface-container-highest'}"
					>
						<span
							class="inline-block h-5 w-5 rounded-full transition-transform {settingsState.useGoogleSearch
								? 'translate-x-5 bg-on-primary'
								: 'translate-x-0.5 bg-outline'}"
						></span>
					</button>
				</div>

				<!-- Locked Grid Specs -->
				<div class="rounded-2xl border border-outline-variant/60 bg-surface-container-low p-3.5">
					<p class="mb-2 text-xs font-semibold tracking-wider text-on-surface-variant uppercase">
						Board Rules (Locked)
					</p>
					<div class="grid grid-cols-3 gap-2 text-center text-xs">
						<div class="rounded-xl bg-surface-container px-2 py-2">
							<span class="block text-base font-bold text-on-surface"
								>{settingsState.nConnections}</span
							>
							<span class="text-on-surface-variant">Groups</span>
						</div>
						<div class="rounded-xl bg-surface-container px-2 py-2">
							<span class="block text-base font-bold text-on-surface">{settingsState.nEntries}</span>
							<span class="text-on-surface-variant">Words each</span>
						</div>
						<div class="rounded-xl bg-surface-container px-2 py-2">
							<span class="block text-base font-bold text-on-surface"
								>{settingsState.maxMistakes}</span
							>
							<span class="text-on-surface-variant">Mistakes</span>
						</div>
					</div>
				</div>
			</div>

			<div class="mt-6 flex justify-end">
				<button
					type="button"
					onclick={() => (settingsState.open = false)}
					class="rounded-full bg-primary px-6 py-2 text-sm font-bold text-on-primary transition-all hover:brightness-105 focus-visible:ring-2 focus-visible:ring-primary focus-visible:outline-none cursor-pointer"
				>
					Done
				</button>
			</div>
		</div>
	</div>
{/if}
