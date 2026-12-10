import type { ThinkingLevelOption } from '#lib/types.ts';
import { MODEL_OPTIONS } from '#lib/utils/formatting.ts';

export type { ThinkingLevelOption };

const SETTINGS_KEY = 'connections.generator.settings';
const VALID_MODELS = new Set<string>(MODEL_OPTIONS.map((m) => m.value));
const VALID_THINKING = new Set<ThinkingLevelOption>(['LOW', 'MEDIUM', 'HIGH', 'XHIGH']);

class SettingsState {
	open = $state(false);
	modelName = $state('gemini-4-hydrogen');
	thinkingLevel = $state<ThinkingLevelOption>('LOW');
	temperature = $state(1);
	puzzleTheme = $state('');
	useGoogleSearch = $state(true);
	nConnections = $state(4);
	nEntries = $state(4);
	maxMistakes = $state(4);

	get allowsXHigh(): boolean {
		return this.modelName === 'gemini-4-hydrogen' || this.modelName === 'gemini-4-neon';
	}

	init() {
		if (typeof window === 'undefined') return;
		try {
			const raw = window.localStorage.getItem(SETTINGS_KEY);
			if (!raw) return;
			const parsed = JSON.parse(raw) as Record<string, unknown>;
			if (typeof parsed.modelName === 'string' && VALID_MODELS.has(parsed.modelName)) {
				this.modelName = parsed.modelName;
			}
			if (
				typeof parsed.thinkingLevel === 'string' &&
				VALID_THINKING.has(parsed.thinkingLevel as ThinkingLevelOption)
			) {
				this.thinkingLevel = parsed.thinkingLevel as ThinkingLevelOption;
			}
			if (!this.allowsXHigh && this.thinkingLevel === 'XHIGH') {
				this.thinkingLevel = 'HIGH';
			}
			if (
				typeof parsed.temperature === 'number' &&
				Number.isFinite(parsed.temperature) &&
				parsed.temperature >= 0 &&
				parsed.temperature <= 2
			) {
				this.temperature = Math.round(parsed.temperature * 10) / 10;
			}
			if (typeof parsed.useGoogleSearch === 'boolean') {
				this.useGoogleSearch = parsed.useGoogleSearch;
			}
		} catch {
			// Ignore malformed or disabled localStorage
		}
	}

	private persist() {
		if (typeof window === 'undefined') return;
		try {
			window.localStorage.setItem(
				SETTINGS_KEY,
				JSON.stringify({
					modelName: this.modelName,
					thinkingLevel: this.thinkingLevel,
					temperature: this.temperature,
					useGoogleSearch: this.useGoogleSearch
				})
			);
		} catch {
			// Ignore storage quota or privacy-mode errors
		}
	}

	setModelName(next: string) {
		if (!VALID_MODELS.has(next)) return;
		this.modelName = next;
		if (!this.allowsXHigh && this.thinkingLevel === 'XHIGH') {
			this.thinkingLevel = 'HIGH';
		}
		this.persist();
	}

	setThinkingLevel(next: ThinkingLevelOption) {
		if (!VALID_THINKING.has(next)) return;
		this.thinkingLevel = !this.allowsXHigh && next === 'XHIGH' ? 'HIGH' : next;
		this.persist();
	}

	setTemperature(next: number) {
		if (!Number.isFinite(next)) return;
		this.temperature = Math.min(2, Math.max(0, Math.round(next * 10) / 10));
		this.persist();
	}

	setUseGoogleSearch(next: boolean) {
		this.useGoogleSearch = next;
		this.persist();
	}
}

export const settingsState = new SettingsState();
