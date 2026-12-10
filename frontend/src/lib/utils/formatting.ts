import type { Game, GameState } from '#lib/types.ts';

export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL as string | undefined) || '/api';

export const SOURCE_REPO_URL =
	(import.meta.env.VITE_SOURCE_URL as string | undefined) ||
	'https://github.com/walkernr/connections';

export const MODEL_OPTIONS = [
	{ value: 'gemini-4-hydrogen', label: 'Gemini 4 Hydrogen' },
	{ value: 'gemini-4-neon', label: 'Gemini 4 Neon' },
	{ value: 'gemini-4-carbon', label: 'Gemini 4 Carbon' }
] as const;

const MODEL_DISPLAY_NAMES: Record<string, string> = {
	'gemini-4-hydrogen': 'Gemini 4 Hydrogen',
	'gemini-4-neon': 'Gemini 4 Neon',
	'gemini-4-carbon': 'Gemini 4 Carbon',
	'gemini-3.8-flash': 'Gemini 3.8 Flash',
	'gemini-3.5-flash-lite': 'Gemini 3.5 Flash Lite',
	'gemini-3.5-flash': 'Gemini 3.5 Flash',
	'gemini-3.1-pro-preview': 'Gemini 3.1 Pro Preview',
	'gemini-3.1-flash-lite': 'Gemini 3.1 Flash Lite'
};

export const formatModelName = (name: string): string => {
	if (!name) return 'Unknown Model';
	return MODEL_DISPLAY_NAMES[name] || name;
};

export const formatThinkingLevel = (level: string): string => {
	if (!level) return 'Low';
	const upper = level.toUpperCase();
	if (upper === 'XHIGH') return 'Extra High';
	const lower = upper.toLowerCase();
	return lower.charAt(0).toUpperCase() + lower.slice(1);
};

export const formatCreator = (playerId: string): string => {
	const raw = (playerId || '').trim() || 'local-player';
	return raw.includes('@') ? raw.split('@')[0] || 'player' : raw;
};

export const formatDate = (
	ts: string,
	options: Intl.DateTimeFormatOptions = { month: 'short', day: 'numeric', year: 'numeric' },
	fallback = 'Recently'
): string => {
	if (!ts) return fallback;
	const d = new Date(ts);
	if (Number.isNaN(d.getTime())) return fallback;
	try {
		return d.toLocaleDateString(undefined, options);
	} catch {
		return fallback;
	}
};

export const difficultyClasses: Record<string, string> = {
	straightforward: 'bg-diff-yellow-bg text-diff-yellow-fg',
	challenging: 'bg-diff-green-bg text-diff-green-fg',
	subtle: 'bg-diff-blue-bg text-diff-blue-fg',
	tricky: 'bg-diff-purple-bg text-diff-purple-fg'
};

export const difficultyOrder: Record<string, number> = {
	straightforward: 1,
	challenging: 2,
	subtle: 3,
	tricky: 4
};

const difficultyEmojis: Record<string, string> = {
	straightforward: '🟨',
	challenging: '🟩',
	subtle: '🟦',
	tricky: '🟪'
};

export const buildShareableResults = (
	gameState: GameState,
	fullGameSolution: Game,
	shareUrl?: string
): string => {
	const entryToDifficulty: Record<string, string> = {};
	for (const conn of fullGameSolution.true_connections) {
		const diff = conn.difficulty.toLowerCase();
		for (const entry of conn.entries) {
			entryToDifficulty[entry] = diff;
		}
	}

	const guesses: string[][] =
		gameState.guess_history && gameState.guess_history.length > 0
			? gameState.guess_history
			: [
					...(gameState.true_connections || []).map((c) => c.entries),
					...(gameState.false_connections || []).map((c) => c.entries)
				];

	const emojiRows = guesses.map((row) =>
		row.map((entry) => difficultyEmojis[entryToDifficulty[entry]] || '⬜').join('')
	);

	const title = gameState.theme ? `Connections — ${gameState.theme}` : 'Connections';
	const meta = `${formatModelName(gameState.model_name)} | Thinking: ${formatThinkingLevel(gameState.model_thinking_level)} | Search: ${(gameState.use_google_search ?? false) ? 'On' : 'Off'}`;
	const url =
		shareUrl ??
		(typeof window !== 'undefined' && gameState.game_id
			? `${window.location.origin}/game/${encodeURIComponent(gameState.game_id)}`
			: '');

	const lines = [title, meta, ...emojiRows];
	if (url) {
		lines.push('', url);
	}
	return lines.join('\n');
};
