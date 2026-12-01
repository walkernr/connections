import { Game, GameState } from '../types';

export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://10.0.0.119:8000';

export const MODEL_DISPLAY_NAMES: Record<string, string> = {
    'gemini-4-hydrogen': 'Gemini 4 Hydrogen',
    'gemini-4-neon': 'Gemini 4 Neon',
    'gemini-4-carbon': 'Gemini 4 Carbon',
    'gemini-3.8-flash': 'Gemini 3.8 Flash',
    'gemini-3.5-flash-lite': 'Gemini 3.5 Flash Lite',
    'gemini-3.5-flash': 'Gemini 3.5 Flash',
    'gemini-3.1-pro-preview': 'Gemini 3.1 Pro Preview',
    'gemini-3.1-flash-lite': 'Gemini 3.1 Flash Lite',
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

export const difficultyColors: Record<string, { background: string; text: string }> = {
    straightforward: { background: '#f8e71c', text: '#000000' },
    challenging: { background: '#a4c639', text: '#000000' },
    subtle: { background: '#4a90e2', text: '#ffffff' },
    tricky: { background: '#9013fe', text: '#ffffff' },
};

export const difficultyEmojis: Record<string, string> = {
    straightforward: '🟨',
    challenging: '🟩',
    subtle: '🟦',
    tricky: '🟪',
};

export const buildShareableResults = (gameState: GameState, fullGameSolution: Game): string => {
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
                  ...(gameState.false_connections || []).map((c) => c.entries),
              ];

    const emojiRows = guesses.map((row) =>
        row.map((entry) => difficultyEmojis[entryToDifficulty[entry]] || '⬜').join('')
    );

    const title = gameState.theme ? `Connections — ${gameState.theme}` : 'Connections';
    const meta = `${formatModelName(gameState.model_name)} | Thinking: ${formatThinkingLevel(gameState.model_thinking_level)} | Search: ${(gameState.use_google_search ?? false) ? 'On' : 'Off'}`;

    return [title, meta, ...emojiRows].join('\n');
};
