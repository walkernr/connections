<script lang="ts">
	import { page } from '$app/state';
	import Icon from '#lib/components/Icon.svelte';
</script>

<svelte:head>
	<title>{page.status === 404 ? 'Page Not Found' : 'Error'} — Connections</title>
</svelte:head>

<div class="flex flex-col items-center py-12">
	<div
		class="w-full max-w-md rounded-[28px] border border-outline-variant/60 bg-surface-container-low px-6 py-8 text-center sm:p-9"
	>
		<p class="text-xs font-bold tracking-wider text-primary uppercase">Error {page.status}</p>
		<h1 class="mt-2 text-2xl font-extrabold text-on-surface">
			{page.status === 404 ? 'Page not found' : 'Something went wrong'}
		</h1>
		<p class="mt-2 text-sm text-on-surface-variant">
			{page.error?.message ||
				(page.status === 404
					? "That page doesn't exist or the link may be out of date."
					: 'An unexpected error occurred.')}
		</p>
		<div class="mt-6 flex flex-wrap justify-center gap-2.5">
			<a
				href="/archive"
				class="inline-flex items-center gap-1.5 rounded-full border border-outline-variant bg-surface-container-lowest px-5 py-2.5 text-sm font-semibold text-on-surface no-underline transition-colors hover:bg-surface-container-high"
			>
				<Icon name="archive" class="h-4 w-4" />
				Browse Archive
			</a>
			<a
				href="/"
				class="inline-flex items-center gap-1.5 rounded-full bg-primary px-5 py-2.5 text-sm font-bold text-on-primary no-underline transition-all hover:brightness-105"
			>
				<Icon name="play" class="h-4 w-4" />
				Back to Home
			</a>
		</div>
	</div>
</div>
