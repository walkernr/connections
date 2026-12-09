export type ThinkingLevelOption = 'LOW' | 'MEDIUM' | 'HIGH' | 'XHIGH';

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

	setModelName(next: string) {
		this.modelName = next;
		if (!this.allowsXHigh && this.thinkingLevel === 'XHIGH') {
			this.thinkingLevel = 'HIGH';
		}
	}
}

export const settingsState = new SettingsState();
