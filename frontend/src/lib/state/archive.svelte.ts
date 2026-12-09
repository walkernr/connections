import { apiRequest } from '#lib/api/client.ts';
import type {
	BrowsableGame,
	BrowsableGamesResponse,
	GameState,
	StatusFilter
} from '#lib/types.ts';
import { formatModelName } from '#lib/utils/formatting.ts';

const PAGE_SIZE = 20;

class ArchiveState {
	games = $state<BrowsableGame[]>([]);
	loading = $state(false);
	loadingMore = $state(false);
	error = $state('');
	loadMoreError = $state('');
	nextCursor = $state<string | null>(null);
	hasMore = $state(false);
	loadedOnce = $state(false);
	dirty = $state(false);

	searchQuery = $state('');
	statusFilter = $state<StatusFilter>('all');
	modelFilter = $state('all');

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
				const creatorMatch = (g.player_id || '').toLowerCase().includes(q);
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
		this.loading = true;
		this.error = '';
		this.loadMoreError = '';
		try {
			const data = await apiRequest<BrowsableGamesResponse>('/game/browse', {
				params: { limit: PAGE_SIZE }
			});
			this.games = data.games || [];
			this.nextCursor = data.next_cursor ?? null;
			this.hasMore = Boolean(data.has_more && data.next_cursor);
			this.loadedOnce = true;
			this.dirty = false;
		} catch (err) {
			console.error('Failed to fetch archive:', err);
			this.error = 'Failed to load games archive.';
		} finally {
			this.loading = false;
		}
	}

	async loadMore() {
		if (!this.nextCursor || this.loadingMore) return;
		this.loadingMore = true;
		this.loadMoreError = '';
		try {
			const data = await apiRequest<BrowsableGamesResponse>('/game/browse', {
				params: { limit: PAGE_SIZE, cursor: this.nextCursor }
			});
			const incoming = data.games || [];
			const seen = new Set(this.games.map((g) => g.game_id));
			this.games = [...this.games, ...incoming.filter((g) => !seen.has(g.game_id))];
			this.nextCursor = data.next_cursor ?? null;
			this.hasMore = Boolean(data.has_more && data.next_cursor);
		} catch (err) {
			console.error('Failed to load more games:', err);
			this.loadMoreError = 'Failed to load more puzzles. Please try again.';
		} finally {
			this.loadingMore = false;
		}
	}
}

export const archiveState = new ArchiveState();
