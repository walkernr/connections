import { goto } from '$app/navigation';
import { page } from '$app/state';
import { ApiError, apiRequest, apiStreamFetch, formatClientError } from '#lib/api/client.ts';
import { archiveState } from '#lib/state/archive.svelte.ts';
import { authState } from '#lib/state/auth.svelte.ts';
import { settingsState } from '#lib/state/settings.svelte.ts';
import type { Game, GameGenerationEvent, GameState, WordItem } from '#lib/types.ts';

const shuffleArray = <T>(items: T[]): T[] => {
	const arr = [...items];
	for (let i = arr.length - 1; i > 0; i--) {
		const j = Math.floor(Math.random() * (i + 1));
		[arr[i], arr[j]] = [arr[j], arr[i]];
	}
	return arr;
};

const createWordItems = (words: string[]): WordItem[] =>
	shuffleArray(
		words.map((word, index) => ({
			id: `${word}-${index}-${Math.random().toString(36).slice(2, 9)}`,
			word
		}))
	);

class GameStore {
	gameState = $state<GameState | null>(null);
	fullGameSolution = $state<Game | null>(null);
	solutionError = $state('');
	shuffledWords = $state<WordItem[]>([]);
	selectedIds = $state<string[]>([]);
	loading = $state(false);
	generating = $state(false);
	submitting = $state(false);
	loadingMessage = $state('');
	loadingSubMessage = $state('Loading');
	generationError = $state('');
	loadError = $state('');
	failedGameId = $state('');
	shaking = $state(false);

	toastOpen = $state(false);
	toastMessage = $state('');
	private toastTimer: ReturnType<typeof setTimeout> | null = null;
	private shakeTimer: ReturnType<typeof setTimeout> | null = null;
	private actionSeq = 0;
	private generationAbort: AbortController | null = null;

	constructor() {
		authState.registerResetHandler(() => this.reset());
	}

	reset() {
		this.actionSeq += 1;
		this.generationAbort?.abort();
		this.generationAbort = null;
		this.gameState = null;
		this.fullGameSolution = null;
		this.solutionError = '';
		this.shuffledWords = [];
		this.selectedIds = [];
		this.loading = false;
		this.generating = false;
		this.submitting = false;
		this.loadingMessage = '';
		this.loadingSubMessage = 'Loading';
		this.generationError = '';
		this.loadError = '';
		this.failedGameId = '';
		this.shaking = false;
	}

	showToast(message: string) {
		this.toastMessage = message;
		this.toastOpen = true;
		if (this.toastTimer) clearTimeout(this.toastTimer);
		this.toastTimer = setTimeout(() => {
			this.toastOpen = false;
		}, 2600);
	}

	triggerShake() {
		this.shaking = false;
		if (this.shakeTimer) clearTimeout(this.shakeTimer);
		requestAnimationFrame(() => {
			this.shaking = true;
			this.shakeTimer = setTimeout(() => {
				this.shaking = false;
			}, 460);
		});
	}

	toggleWord(id: string) {
		if (!this.gameState || this.gameState.won || this.gameState.lost || this.submitting) return;
		if (this.selectedIds.includes(id)) {
			this.selectedIds = this.selectedIds.filter((w) => w !== id);
		} else if (this.selectedIds.length < this.gameState.n_entries) {
			this.selectedIds = [...this.selectedIds, id];
		}
	}

	deselectAll() {
		if (this.submitting) return;
		this.selectedIds = [];
	}

	shuffleWords() {
		if (this.submitting) return;
		this.shuffledWords = shuffleArray(this.shuffledWords);
	}

	exitGame() {
		this.actionSeq += 1;
		this.gameState = null;
		this.fullGameSolution = null;
		this.solutionError = '';
		this.shuffledWords = [];
		this.selectedIds = [];
		this.loadError = '';
		this.failedGameId = '';
		if (!this.generating) {
			this.loading = false;
		}
	}

	async fetchSolutionIfEnded(gs: GameState, { refreshPlayer = true } = {}) {
		if (!(gs.won || gs.lost)) return;
		if (this.fullGameSolution?.game_id === gs.game_id) return;
		this.solutionError = '';
		try {
			const solution = await apiRequest<Game>('/game/fetch', {
				method: 'POST',
				body: { game_id: gs.game_id }
			});
			if (this.gameState?.game_id !== gs.game_id) return;
			this.fullGameSolution = solution;
			if (refreshPlayer) {
				await authState.fetchPlayer();
			}
		} catch (err) {
			if (this.gameState?.game_id !== gs.game_id) return;
			this.solutionError = formatClientError(err, 'Failed to load puzzle solution.');
			console.error('Failed to fetch game solution:', err);
		}
	}

	async startNewGame(): Promise<string | null> {
		if (this.generating) return null;

		const seq = ++this.actionSeq;
		this.generating = true;
		this.loading = true;
		this.loadingMessage = 'Consulting the Game Master';
		this.loadingSubMessage = 'Thinking';
		this.generationError = '';
		this.loadError = '';
		this.failedGameId = '';
		this.gameState = null;
		this.fullGameSolution = null;
		this.solutionError = '';
		this.selectedIds = [];
		this.shuffledWords = [];

		let createdGameId: string | null = null;
		const controller = new AbortController();
		this.generationAbort = controller;

		try {
			if (page.url.pathname !== '/') {
				await goto('/');
			}

			const response = await apiStreamFetch('/game/create', {
				method: 'POST',
				signal: controller.signal,
				body: {
					player_id: authState.player?.player_id || 'local-player',
					model_name: settingsState.modelName,
					model_thinking_level: settingsState.thinkingLevel,
					model_generation_temperature: settingsState.temperature,
					n_connections: settingsState.nConnections,
					n_entries: settingsState.nEntries,
					max_mistakes: settingsState.maxMistakes,
					theme: settingsState.puzzleTheme.trim() || undefined,
					use_google_search: settingsState.useGoogleSearch
				}
			});

			const reader = response.body?.getReader();
			if (!reader) throw new Error('Failed to read puzzle generation stream.');

			const decoder = new TextDecoder();
			let buffer = '';

			const processChunkLines = async (lines: string[]) => {
				for (const line of lines) {
					if (!line.trim()) continue;
					let event: GameGenerationEvent;
					try {
						event = JSON.parse(line);
					} catch (e) {
						console.error('Error parsing SSE event:', e);
						continue;
					}

					if (event.type === 'status') {
						if (seq === this.actionSeq) {
							const msg = (event.message || '').replace(/\.+$/, '').trim();
							if (!msg || msg === 'Thinking') {
								if (!this.loadingSubMessage || this.loadingSubMessage === 'Loading') {
									this.loadingSubMessage = 'Thinking';
								}
							} else if (msg.startsWith('Consulting the Game Master')) {
								this.loadingMessage = 'Consulting the Game Master';
								this.loadingSubMessage = 'Thinking';
							} else {
								this.loadingSubMessage = msg;
							}
						}
					} else if (event.type === 'retry') {
						if (seq === this.actionSeq) {
							this.loadingSubMessage = (event.message || 'Retrying').replace(/\.+$/, '').trim();
						}
					} else if (event.type === 'result' && event.data) {
						const game = event.data;
						createdGameId = game.game_id;
						archiveState.invalidate();

						// If the user opened another game while this was generating, don't clobber it.
						if (seq === this.actionSeq) {
							this.loadingSubMessage = 'Opening puzzle';
							const started = await apiRequest<GameState>('/session/get', {
								method: 'POST',
								body: {
									game_id: game.game_id,
									player_id: authState.player?.player_id || 'local-player'
								}
							});
							if (seq === this.actionSeq) {
								this.gameState = started;
								this.shuffledWords = createWordItems(started.remaining_entries);
								archiveState.syncGameProgress(started);
								await authState.fetchPlayer();
							}
						}
					} else if (event.type === 'error') {
						throw new Error(event.message || 'Puzzle generation failed. Please try again.');
					}
				}
			};

			while (true) {
				const { done, value } = await reader.read();
				if (done) break;

				buffer += decoder.decode(value, { stream: true });
				const lines = buffer.split('\n\n');
				buffer = lines.pop() || '';
				await processChunkLines(lines);
			}

			// Flush remaining decoded bytes and trailing event
			buffer += decoder.decode();
			if (buffer.trim()) {
				await processChunkLines(buffer.split('\n\n'));
			}

			if (!createdGameId && !controller.signal.aborted) {
				throw new Error('Connection closed before puzzle finished generating. Please try again.');
			}
		} catch (err: unknown) {
			if (!controller.signal.aborted && seq === this.actionSeq) {
				this.generationError = formatClientError(
					err,
					'Unable to generate a puzzle. Please try again.'
				);
			}
			console.error('Failed to start new game:', err);
		} finally {
			if (this.generationAbort === controller) {
				this.generationAbort = null;
			}
			this.generating = false;
			if (seq === this.actionSeq) {
				this.loading = false;
			}
		}

		if (createdGameId) {
			if (seq === this.actionSeq && page.url.pathname === '/') {
				await goto(`/game/${encodeURIComponent(createdGameId)}`);
			} else if (seq === this.actionSeq) {
				this.showToast('New puzzle is ready on the Play tab!');
			} else {
				this.showToast('New puzzle added to Archive!');
			}
		}

		return createdGameId;
	}

	async loadGame(gameId: string) {
		if (this.gameState?.game_id === gameId && !this.loadError) {
			if ((this.gameState.won || this.gameState.lost) && !this.fullGameSolution) {
				await this.fetchSolutionIfEnded(this.gameState);
			}
			return;
		}

		const seq = ++this.actionSeq;
		this.loading = true;
		this.loadingMessage = '';
		this.loadingSubMessage = 'Loading puzzle';
		this.loadError = '';
		this.failedGameId = '';
		this.gameState = null;
		this.fullGameSolution = null;
		this.solutionError = '';
		this.selectedIds = [];
		this.shuffledWords = [];

		try {
			const gs = await apiRequest<GameState>('/session/get', {
				method: 'POST',
				body: {
					game_id: gameId,
					player_id: authState.player?.player_id || 'local-player'
				}
			});
			if (seq !== this.actionSeq) return;
			this.gameState = gs;
			this.shuffledWords = createWordItems(gs.remaining_entries);
			archiveState.syncGameProgress(gs);
			if (gs.won || gs.lost) {
				await this.fetchSolutionIfEnded(gs, { refreshPlayer: false });
			}
		} catch (err: unknown) {
			if (seq !== this.actionSeq) return;
			this.failedGameId = gameId;
			if (err instanceof ApiError && (err.status === 404 || err.status === 422)) {
				this.loadError = 'Puzzle not found. It may have been removed or the link is invalid.';
			} else {
				this.loadError = formatClientError(err, 'Failed to load puzzle.');
			}
			console.error('Failed to load game:', err);
		} finally {
			if (seq === this.actionSeq) {
				this.loading = false;
			}
		}
	}

	async submitGuess() {
		if (!this.gameState || this.selectedIds.length !== this.gameState.n_entries || this.submitting) {
			return;
		}
		const seq = this.actionSeq;
		const prev = this.gameState;
		this.submitting = true;
		try {
			const guessWords = this.selectedIds.map(
				(id) => this.shuffledWords.find((w) => w.id === id)?.word || ''
			);
			const nextState = await apiRequest<GameState>('/session/submit', {
				method: 'POST',
				body: {
					player_id: authState.player?.player_id || 'local-player',
					game_id: prev.game_id,
					entries: guessWords
				}
			});

			if (seq !== this.actionSeq || this.gameState?.game_id !== prev.game_id) {
				return;
			}

			const isMatch = nextState.remaining_entries.length < prev.remaining_entries.length;
			const isTerminal = Boolean(nextState.won || nextState.lost);
			if (isMatch) {
				this.showToast('Correct!');
				this.gameState = nextState;
				this.shuffledWords = createWordItems(nextState.remaining_entries);
				this.selectedIds = [];
				if (!isTerminal) {
					await authState.fetchPlayer();
				}
			} else {
				const isRepeat =
					prev.false_connections?.some(
						(fc) =>
							fc.entries.length === guessWords.length &&
							fc.entries.every((e) => guessWords.includes(e))
					) || false;

				const matchingFalse = nextState.false_connections?.find(
					(fc) =>
						fc.entries.length === guessWords.length &&
						fc.entries.every((e) => guessWords.includes(e))
				);
				const isOneAway = matchingFalse?.one_away || false;

				this.gameState = nextState;
				this.triggerShake();

				if (isRepeat) {
					this.showToast(
						isOneAway ? 'Already tried that group! (One away...)' : 'Already tried that group!'
					);
				} else if (isOneAway) {
					this.showToast('One away...');
				} else {
					this.showToast('Incorrect');
				}
			}

			archiveState.syncGameProgress(nextState);
			if (isTerminal) {
				await this.fetchSolutionIfEnded(nextState, { refreshPlayer: true });
			}
		} catch (err: unknown) {
			if (seq !== this.actionSeq) return;
			// Non-fatal submission errors should not wipe the active board
			this.showToast(formatClientError(err, 'Failed to submit guess. Please try again.'));
			console.error('Submission failed:', err);
		} finally {
			this.submitting = false;
		}
	}
}

export const gameStore = new GameStore();
