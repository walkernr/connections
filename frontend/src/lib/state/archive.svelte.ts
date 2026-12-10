import { apiRequest, formatClientError } from '#lib/api/client.ts';
import { authState } from '#lib/state/auth.svelte.ts';
import type {
	BrowsableGame,
	BrowsableGamesResponse,
	GameState,
	StatusFilter
} from '#lib/types.ts';
import { formatCreator, formatModelName } from '#lib/utils/formatting.ts';

const PAGE_SIZE = 20;

class ArchiveState {
	games = $state<BrowsableGame[]>([]);
	loading = $state(false);
	loadingMore = $state(false);
	error = $state('');
	refreshError = $state('');
	loadMoreError = $state('');
	nextCursor = $state<string | null>(null);
	hasMore = $state(false);
	loadedOnce = $state(false);
	dirty = $state(false);

	searchQuery = $state('');
	statusFilter = $state<StatusFilter>('all');
	modelFilter = $state('all');

	private requestSeq = 0;

	constructor() {
		authState.registerResetHandler(() => this.reset());
	}

	reset() {
		this.requestSeq += 1;
		this.games = [];
		this.loading = false;
		this.loadingMore = false;
		this.error = '';
		this.refreshError = '';
		this.loadMoreError = '';
		this.nextCursor = null;
		this.hasMore = false;
		this.loadedOnce = false;
		this.dirty = false;
		this.clearFilters();
	}

	get availableModels(): string[] {
		const seen = new Set<string>();
		const list: string[] = [];
		for (const g of this.games) {
			if (g.model_name && !seen.has(g.model_name)) {
				seen.add(g.model_name);
				list.push(g.model_name);
			}
		}
		return list;
	}

	get filteredGames(): BrowsableGame[] {
		const q = this.searchQuery.trim().toLowerCase();
		return this.games.filter((g) => {
			if (this.statusFilter === 'unplayed' && g.progress.started) return false;
			if (this.statusFilter === 'in_progress' && (!g.progress.started || g.progress.completed)) {
				return false;
			}
			if (this.statusFilter === 'won' && !g.progress.won) return false;
			if (this.statusFilter === 'lost' && !g.progress.lost) return false;

			if (this.modelFilter !== 'all' && g.model_name !== this.modelFilter) return false;

			if (q) {
				const themeMatch = (g.theme || '').toLowerCase().includes(q);
				const creatorMatch = formatCreator(g.player_id).toLowerCase().includes(q);
				const modelMatch = formatModelName(g.model_name).toLowerCase().includes(q);
				if (!themeMatch && !creatorMatch && !modelMatch) return false;
			}
			return true;
		});
	}

	get hasActiveFilters(): boolean {
		return (
			this.searchQuery.trim() !== '' || this.statusFilter !== 'all' || this.modelFilter !== 'all'
		);
	}

	clearFilters() {
		this.searchQuery = '';
		this.statusFilter = 'all';
		this.modelFilter = 'all';
	}

	invalidate() {
		this.dirty = true;
	}

	syncGameProgress(gs: GameState) {
		this.dirty = true;
		const idx = this.games.findIndex((g) => g.game_id === gs.game_id);
		if (idx === -1) return;
		const existing = this.games[idx];
		this.games[idx] = {
			...existing,
			progress: {
				...existing.progress,
				started: true,
				completed: Boolean(gs.won || gs.lost),
				won: Boolean(gs.won),
				lost: Boolean(gs.lost),
				mistakes: gs.mistakes,
				connections_found: gs.true_connections?.length ?? 0,
				turns:
					gs.guess_history?.length ??
					(gs.true_connections?.length ?? 0) + (gs.false_connections?.length ?? 0)
			}
		};
	}

	async fetchInitial(force = false) {
		if (this.loadedOnce && !force && !this.dirty) return;
		const seq = ++this.requestSeq;
		this.loading = true;
		this.loadingMore = false;
		if (!this.loadedOnce) {
			this.error = '';
		}
		this.refreshError = '';
		this.loadMoreError = '';
		try {
			const data = await apiRequest<BrowsableGamesResponse>('/game/browse', {
				params: { limit: PAGE_SIZE }
			});
			if (seq !== this.requestSeq) return;
			this.games = data.games || [];
			this.nextCursor = data.next_cursor ?? null;
			this.hasMore = Boolean(data.has_more && data.next_cursor);
			this.loadedOnce = true;
			this.dirty = false;
			this.error = '';
			if (this.modelFilter !== 'all' && !this.availableModels.includes(this.modelFilter)) {
				this.modelFilter = 'all';
			}
		} catch (err) {
			if (seq !== this.requestSeq) return;
			console.error('Failed to fetch archive:', err);
			const msg = formatClientError(err, 'Failed to load games archive.');
			if (this.loadedOnce) {
				this.refreshError = msg;
			} else {
				this.error = msg;
			}
		} finally {
			if (seq === this.requestSeq) {
				this.loading = false;
			}
		}
	}

	async loadMore() {
		if (!this.nextCursor || this.loadingMore || this.loading) return;
		const seq = this.requestSeq;
		this.loadingMore = true;
		this.loadMoreError = '';
		try {
			const data = await apiRequest<BrowsableGamesResponse>('/game/browse', {
				params: { limit: PAGE_SIZE, cursor: this.nextCursor }
			});
			if (seq !== this.requestSeq) return;
			const incoming = data.games || [];
			const seen = new Set(this.games.map((g) => g.game_id));
			this.games = [...this.games, ...incoming.filter((g) => !seen.has(g.game_id))];
			this.nextCursor = data.next_cursor ?? null;
			this.hasMore = Boolean(data.has_more && data.next_cursor);
		} catch (err) {
			if (seq !== this.requestSeq) return;
			console.error('Failed to load more games:', err);
			this.loadMoreError = formatClientError(err, 'Failed to load more puzzles. Please try again.');
		} finally {
			if (seq === this.requestSeq) {
				this.loadingMore = false;
			}
		}
	}
}

export const archiveState = new ArchiveState();
