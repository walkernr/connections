export interface AuthMePayload {
	email: string;
	auth_required: boolean;
	is_admin?: boolean;
	pending_access_requests?: number;
}

export interface TrueConnection {
	difficulty: string;
	description: string;
	explanation?: string | null;
	entries: string[];
}

export interface FalseConnection {
	entries: string[];
	one_away: boolean;
}

export interface CreatedGameSummary {
	player_id: string;
	game_id: string;
	model_name: string;
	model_thinking_level: string;
	model_generation_temperature: number;
	max_creation_retries: number;
	n_connections: number;
	n_entries: number;
	max_mistakes: number;
	creation_tries: number;
	theme?: string | null;
	use_google_search?: boolean;
}

export interface Game extends CreatedGameSummary {
	true_connections: TrueConnection[];
}

export interface GameState {
	player_id: string;
	game_id: string;
	model_name: string;
	model_thinking_level: string;
	model_generation_temperature: number;
	max_creation_retries: number;
	n_connections: number;
	n_entries: number;
	max_mistakes: number;
	creation_tries: number;
	mistakes: number;
	won: boolean;
	lost: boolean;
	remaining_entries: string[];
	turn_count: number;
	guess_history?: string[][];
	true_connections: TrueConnection[];
	false_connections: FalseConnection[];
	theme?: string | null;
	use_google_search?: boolean;
}

export interface Player {
	player_id: string;
	games_created: number;
	games_played: number;
	games_won: number;
	games_lost: number;
	zero_mistakes: number;
	one_mistake: number;
	two_mistakes: number;
	three_mistakes: number;
	four_mistakes: number;
	tricky_first: number;
	subtle_first: number;
	challenging_first: number;
	straightforward_first: number;
	submissions: number;
	correct_submissions: number;
	repeat_submissions: number;
	one_away_submissions: number;
	invalid_submissions: number;
	incorrect_submissions: number;
}

export interface GameGenerationEvent {
	type: 'status' | 'retry' | 'result' | 'error' | string;
	message?: string;
	data?: CreatedGameSummary;
}

export interface BrowsableGame extends CreatedGameSummary {
	timestamp: string;
	progress: {
		started: boolean;
		completed: boolean;
		won: boolean;
		lost: boolean;
		mistakes: number;
		connections_found: number;
		turns: number;
	};
}

export interface BrowsableGamesResponse {
	games: BrowsableGame[];
	next_cursor?: string | null;
	has_more?: boolean;
}

export interface WordItem {
	id: string;
	word: string;
}

export type PaletteId = 'garnet' | 'terracotta' | 'indigo' | 'sage';
export type ColorMode = 'dark' | 'light';
export type StatusFilter = 'all' | 'unplayed' | 'in_progress' | 'won' | 'lost';
export type ThinkingLevelOption = 'LOW' | 'MEDIUM' | 'HIGH' | 'XHIGH';
