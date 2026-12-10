import type { ColorMode, PaletteId } from '#lib/types.ts';

interface PaletteOption {
	id: PaletteId;
	label: string;
	subtitle: string;
	swatchLight: string;
	swatchDark: string;
	surfaceDark: string;
}

export const PALETTE_OPTIONS: PaletteOption[] = [
	{
		id: 'garnet',
		label: 'Garnet',
		subtitle: 'Mulberry & Rose-Stone',
		swatchLight: '#8e2452',
		swatchDark: '#f5a7c7',
		surfaceDark: '#261c21'
	},
	{
		id: 'terracotta',
		label: 'Terracotta',
		subtitle: 'Warm Clay & Espresso',
		swatchLight: '#8e492c',
		swatchDark: '#f9b597',
		surfaceDark: '#25201c'
	},
	{
		id: 'indigo',
		label: 'Indigo',
		subtitle: 'Slate Blue & Cool Mist',
		swatchLight: '#395796',
		swatchDark: '#adc6ff',
		surfaceDark: '#1f222b'
	},
	{
		id: 'sage',
		label: 'Sage',
		subtitle: 'Eucalyptus & Alabaster',
		swatchLight: '#2b634b',
		swatchDark: '#93d5b3',
		surfaceDark: '#1e231e'
	}
];

const PALETTE_KEY = 'connections.m3.palette';
const MODE_KEY = 'connections.m3.mode';
const VALID_PALETTES = new Set<PaletteId>(['garnet', 'terracotta', 'indigo', 'sage']);

function safeStorageGet(key: string): string | null {
	try {
		return window.localStorage.getItem(key);
	} catch {
		return null;
	}
}

function safeStorageSet(key: string, value: string): void {
	try {
		window.localStorage.setItem(key, value);
	} catch {
		// Ignore storage quota or privacy-mode SecurityError
	}
}

class ThemeState {
	palette = $state<PaletteId>('garnet');
	mode = $state<ColorMode>('dark');

	init() {
		if (typeof window === 'undefined') return;
		const savedPalette = safeStorageGet(PALETTE_KEY) as PaletteId | null;
		const savedMode = safeStorageGet(MODE_KEY) as ColorMode | null;
		if (savedPalette && VALID_PALETTES.has(savedPalette)) {
			this.palette = savedPalette;
		}
		if (savedMode === 'dark' || savedMode === 'light') {
			this.mode = savedMode;
		}
		this.apply();
	}

	setPalette(next: PaletteId) {
		this.palette = next;
		if (typeof window !== 'undefined') {
			safeStorageSet(PALETTE_KEY, next);
		}
		this.apply();
	}

	setMode(next: ColorMode) {
		this.mode = next;
		if (typeof window !== 'undefined') {
			safeStorageSet(MODE_KEY, next);
		}
		this.apply();
	}

	toggleMode() {
		this.setMode(this.mode === 'dark' ? 'light' : 'dark');
	}

	apply() {
		if (typeof document === 'undefined') return;
		document.documentElement.dataset.palette = this.palette;
		document.documentElement.dataset.mode = this.mode;
	}
}

export const themeState = new ThemeState();
