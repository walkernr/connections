<script lang="ts">
	import { fade, scale } from 'svelte/transition';
	import { ApiError, apiRequest } from '#lib/api/client.ts';
	import BrailleSpinner from '#lib/components/BrailleSpinner.svelte';
	import Icon from '#lib/components/Icon.svelte';
	import { authState } from '#lib/state/auth.svelte.ts';
	import { gameStore } from '#lib/state/game.svelte.ts';
	import { formatDate } from '#lib/utils/formatting.ts';
	import { focusTrap } from '#lib/utils/modal.ts';

	interface PendingRequest {
		email: string;
		name: string;
		note: string;
		status: string;
		requested_at: string;
	}

	interface AccessOverview {
		pending_requests: PendingRequest[];
		allowed_emails: string[];
		admin_emails: string[];
		bootstrap_emails: string[];
		auth_required: boolean;
	}

	let loading = $state(false);
	let busyEmail = $state('');
	let confirmingRemove = $state('');
	let newEmail = $state('');
	let addingEmail = $state(false);
	let error = $state('');
	let overview = $state<AccessOverview | null>(null);
	let overviewSeq = 0;

	const isMutating = $derived(Boolean(busyEmail) || addingEmail);

	const protectedEmails = $derived.by(() => {
		const set = new Set<string>();
		if (!overview) return set;
		for (const e of overview.admin_emails) set.add(e.toLowerCase());
		for (const e of overview.bootstrap_emails) set.add(e.toLowerCase());
		if (authState.player?.player_id) set.add(authState.player.player_id.toLowerCase());
		return set;
	});

	async function loadOverview() {
		const seq = ++overviewSeq;
		loading = true;
		error = '';
		confirmingRemove = '';
		try {
			const data = await apiRequest<AccessOverview>('/admin/access');
			if (seq !== overviewSeq) return;
			overview = data;
			authState.pendingAccessRequests = data.pending_requests.length;
		} catch (err: unknown) {
			if (seq !== overviewSeq) return;
			error = err instanceof ApiError ? err.detail || 'Failed to load access list.' : 'Failed to load access list.';
		} finally {
			if (seq === overviewSeq) {
				loading = false;
			}
		}
	}

	$effect(() => {
		if (authState.adminDialogOpen && authState.isAdmin) {
			void loadOverview();
		}
	});

	function handleKeydown(e: KeyboardEvent) {
		if (authState.adminDialogOpen && e.key === 'Escape') {
			authState.adminDialogOpen = false;
		}
	}

	function handleBackdropClick(e: MouseEvent) {
		if (e.target === e.currentTarget) {
			authState.adminDialogOpen = false;
		}
	}

	async function handleApprove(email: string) {
		if (isMutating) return;
		busyEmail = email;
		error = '';
		try {
			await apiRequest('/admin/access/approve', {
				method: 'POST',
				body: { email }
			});
			gameStore.showToast(`Approved ${email}`);
			await loadOverview();
		} catch (err: unknown) {
			error = err instanceof ApiError ? err.detail : 'Failed to approve user.';
		} finally {
			busyEmail = '';
		}
	}

	async function handleDeny(email: string) {
		if (isMutating) return;
		busyEmail = email;
		error = '';
		try {
			await apiRequest('/admin/access/deny', {
				method: 'POST',
				body: { email }
			});
			gameStore.showToast(`Denied request for ${email}`);
			await loadOverview();
		} catch (err: unknown) {
			error = err instanceof ApiError ? err.detail : 'Failed to deny request.';
		} finally {
			busyEmail = '';
		}
	}

	async function handleAddEmail() {
		const trimmed = newEmail.trim().toLowerCase();
		if (!trimmed || isMutating) return;
		addingEmail = true;
		error = '';
		try {
			await apiRequest('/admin/access/approve', {
				method: 'POST',
				body: { email: trimmed }
			});
			newEmail = '';
			gameStore.showToast(`Added ${trimmed}`);
			await loadOverview();
		} catch (err: unknown) {
			error = err instanceof ApiError ? err.detail : 'Failed to add email.';
		} finally {
			addingEmail = false;
		}
	}

	async function handleRemove(email: string) {
		if (isMutating) return;
		if (confirmingRemove !== email) {
			confirmingRemove = email;
			return;
		}
		busyEmail = email;
		error = '';
		try {
			await apiRequest('/admin/access/remove', {
				method: 'POST',
				body: { email }
			});
			confirmingRemove = '';
			gameStore.showToast(`Removed ${email}`);
			await loadOverview();
		} catch (err: unknown) {
			error = err instanceof ApiError ? err.detail : 'Failed to remove user.';
		} finally {
			busyEmail = '';
		}
	}

	function formatRequestTime(ts: string): string {
		return formatDate(
			ts,
			{ month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' },
			''
		);
	}
</script>

<svelte:window onkeydown={handleKeydown} />

{#if authState.adminDialogOpen && authState.isAdmin}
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
			aria-labelledby="admin-access-title"
			in:scale={{ start: 0.95, duration: 180 }}
			out:scale={{ start: 0.96, duration: 130 }}
			class="relative z-10 max-h-[88vh] w-full max-w-lg overflow-y-auto rounded-[28px] border border-outline-variant bg-surface-container-high p-6 text-on-surface shadow-2xl focus:outline-none"
		>
			<div class="mb-4 flex items-center justify-between gap-2">
				<div class="flex items-center gap-2.5">
					<div
						class="flex h-9 w-9 items-center justify-center rounded-full bg-primary-container text-on-primary-container"
					>
						<Icon name="shield" class="h-5 w-5" />
					</div>
					<div>
						<h2 id="admin-access-title" class="text-lg font-bold leading-tight">
							Access Management
						</h2>
						{#if overview && !overview.auth_required}
							<span class="text-[11px] font-semibold text-on-surface-variant">
								Local dev mode (dev Firestore)
							</span>
						{/if}
					</div>
				</div>
				<div class="flex items-center gap-1">
					<button
						type="button"
						onclick={loadOverview}
						disabled={loading || isMutating}
						aria-label="Refresh access list"
						title="Refresh"
						class="inline-flex h-9 w-9 items-center justify-center rounded-full text-on-surface-variant transition-colors hover:bg-surface-container-highest hover:text-on-surface focus-visible:ring-2 focus-visible:ring-primary focus-visible:outline-none disabled:opacity-50 cursor-pointer"
					>
						<Icon name="refresh" class="h-4 w-4 {loading ? 'animate-spin' : ''}" />
					</button>
					<button
						type="button"
						onclick={() => (authState.adminDialogOpen = false)}
						aria-label="Close access management"
						class="inline-flex h-9 w-9 items-center justify-center rounded-full text-on-surface-variant transition-colors hover:bg-surface-container-highest hover:text-on-surface focus-visible:ring-2 focus-visible:ring-primary focus-visible:outline-none cursor-pointer"
					>
						<Icon name="close" class="h-5 w-5" />
					</button>
				</div>
			</div>

			{#if error}
				<div
					class="mb-4 rounded-2xl bg-error-container px-4 py-3 text-xs font-semibold text-on-error-container"
				>
					{error}
				</div>
			{/if}

			{#if loading && !overview}
				<div role="status" aria-live="polite" class="flex justify-center py-10">
					<p class="inline-flex items-center gap-2 text-sm font-medium text-on-surface-variant">
						<BrailleSpinner class="text-base text-primary" />
						<span>Loading access settings</span>
					</p>
				</div>
			{:else if overview}
				<div class="space-y-5">
					<!-- Pending Requests -->
					<section>
						<div class="mb-2 flex items-center justify-between">
							<h3
								class="text-xs font-semibold tracking-wider text-on-surface-variant uppercase"
							>
								Pending Requests
							</h3>
							<span
								class="rounded-full bg-surface-container-highest px-2 py-0.5 text-xs font-bold text-on-surface"
							>
								{overview.pending_requests.length}
							</span>
						</div>

						{#if overview.pending_requests.length === 0}
							<div
								class="rounded-2xl border border-outline-variant/60 bg-surface-container-low px-4 py-3.5 text-center text-xs text-on-surface-variant"
							>
								No pending access requests.
							</div>
						{:else}
							<div class="space-y-2">
								{#each overview.pending_requests as req (req.email)}
									<div
										class="rounded-2xl border border-outline-variant/70 bg-surface-container-low p-3.5"
									>
										<div class="flex items-start justify-between gap-2">
											<div class="min-w-0">
												<p class="truncate text-sm font-bold text-on-surface">
													{req.name || req.email}
												</p>
												{#if req.name}
													<p class="truncate text-xs text-on-surface-variant">{req.email}</p>
												{/if}
											</div>
											{#if req.requested_at}
												<span class="shrink-0 text-[11px] text-on-surface-variant">
													{formatRequestTime(req.requested_at)}
												</span>
											{/if}
										</div>

										{#if req.note}
											<p
												class="mt-2 rounded-xl bg-surface-container px-3 py-2 text-xs text-on-surface italic"
											>
												"{req.note}"
											</p>
										{/if}

										<div class="mt-3 flex justify-end gap-2">
											<button
												type="button"
												onclick={() => handleDeny(req.email)}
												disabled={isMutating}
												class="rounded-full border border-outline-variant bg-surface-container-lowest px-3.5 py-1.5 text-xs font-semibold text-on-surface-variant transition-colors hover:bg-error-container hover:text-on-error-container disabled:opacity-50 cursor-pointer"
											>
												Deny
											</button>
											<button
												type="button"
												onclick={() => handleApprove(req.email)}
												disabled={isMutating}
												class="rounded-full bg-primary px-4 py-1.5 text-xs font-bold text-on-primary transition-all hover:brightness-105 disabled:opacity-50 cursor-pointer"
											>
												Approve
											</button>
										</div>
									</div>
								{/each}
							</div>
						{/if}
					</section>

					<!-- Authorized Users -->
					<section>
						<div class="mb-2 flex items-center justify-between">
							<h3
								class="text-xs font-semibold tracking-wider text-on-surface-variant uppercase"
							>
								Authorized Users
							</h3>
							<span
								class="rounded-full bg-surface-container-highest px-2 py-0.5 text-xs font-bold text-on-surface"
							>
								{overview.allowed_emails.length}
							</span>
						</div>

						<!-- Direct Add Form -->
						<div class="mb-3 flex gap-2">
							<input
								type="email"
								aria-label="Pre-approve user email address"
								bind:value={newEmail}
								placeholder="Pre-approve email (e.g. friend@example.com)"
								onkeydown={(e) => {
									if (e.key === 'Enter') handleAddEmail();
								}}
								class="min-w-0 flex-1 rounded-full border border-outline-variant bg-surface-container-lowest px-4 py-2 text-xs text-on-surface placeholder:text-on-surface-variant/80 focus:border-primary focus:ring-2 focus:ring-primary/25 focus:outline-none"
							/>
							<button
								type="button"
								onclick={handleAddEmail}
								disabled={!newEmail.trim() || isMutating}
								class="shrink-0 rounded-full bg-secondary-container px-4 py-2 text-xs font-bold text-on-secondary-container transition-all hover:brightness-105 disabled:opacity-40 cursor-pointer"
							>
								{addingEmail ? 'Adding...' : 'Add'}
							</button>
						</div>

						{#if overview.allowed_emails.length === 0}
							<div
								class="rounded-2xl border border-outline-variant/60 bg-surface-container-low px-4 py-3.5 text-center text-xs text-on-surface-variant"
							>
								No emails in allowlist yet.
							</div>
						{:else}
							<div
								class="max-h-56 divide-y divide-outline-variant/40 overflow-y-auto rounded-2xl border border-outline-variant/60 bg-surface-container-low"
							>
								{#each overview.allowed_emails as email (email)}
									{@const isProtected = protectedEmails.has(email.toLowerCase())}
									<div class="flex items-center justify-between gap-2 px-3.5 py-2.5">
										<span class="min-w-0 truncate text-xs font-medium text-on-surface">
											{email}
										</span>
										{#if isProtected}
											<span
												class="shrink-0 rounded-full bg-primary-container px-2.5 py-0.5 text-[11px] font-bold text-on-primary-container"
											>
												Admin
											</span>
										{:else}
											<button
												type="button"
												onclick={() => handleRemove(email)}
												disabled={isMutating}
												title={confirmingRemove === email
													? `Confirm removing ${email}`
													: `Remove access for ${email}`}
												aria-label={confirmingRemove === email
													? `Confirm removing access for ${email}`
													: `Remove access for ${email}`}
												class="inline-flex shrink-0 items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-semibold transition-colors disabled:opacity-50 cursor-pointer {confirmingRemove ===
												email
													? 'bg-error text-on-error'
													: 'text-on-surface-variant hover:bg-error-container hover:text-on-error-container'}"
											>
												{#if confirmingRemove === email}
													Confirm?
												{:else}
													<Icon name="trash" class="h-3.5 w-3.5" />
												{/if}
											</button>
										{/if}
									</div>
								{/each}
							</div>
						{/if}
					</section>
				</div>
			{/if}

			<div class="mt-6 flex justify-end">
				<button
					type="button"
					onclick={() => (authState.adminDialogOpen = false)}
					class="rounded-full bg-primary px-6 py-2 text-sm font-bold text-on-primary transition-all hover:brightness-105 focus-visible:ring-2 focus-visible:ring-primary focus-visible:outline-none cursor-pointer"
				>
					Done
				</button>
			</div>
		</div>
	</div>
{/if}
