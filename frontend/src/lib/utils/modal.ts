const FOCUSABLE_SELECTOR = [
	'a[href]',
	'button:not([disabled])',
	'input:not([disabled])',
	'select:not([disabled])',
	'textarea:not([disabled])',
	'[tabindex]:not([tabindex="-1"])'
].join(', ');

export function focusTrap(node: HTMLElement) {
	if (typeof document === 'undefined') return {};

	const previouslyFocused =
		document.activeElement instanceof HTMLElement ? document.activeElement : null;
	const previousOverflow = document.body.style.overflow;
	document.body.style.overflow = 'hidden';

	const getFocusable = () =>
		Array.from(node.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)).filter(
			(el) => el.offsetParent !== null
		);

	// Focus the first focusable control (or dialog container itself)
	requestAnimationFrame(() => {
		const focusables = getFocusable();
		if (focusables.length > 0) {
			focusables[0].focus();
		} else {
			node.focus();
		}
	});

	function handleKeydown(e: KeyboardEvent) {
		if (e.key !== 'Tab') return;
		const focusables = getFocusable();
		if (focusables.length === 0) {
			e.preventDefault();
			return;
		}
		const first = focusables[0];
		const last = focusables[focusables.length - 1];
		const active = document.activeElement;

		if (e.shiftKey) {
			if (active === first || !node.contains(active)) {
				e.preventDefault();
				last.focus();
			}
		} else if (active === last || !node.contains(active)) {
			e.preventDefault();
			first.focus();
		}
	}

	node.addEventListener('keydown', handleKeydown);

	return {
		destroy() {
			node.removeEventListener('keydown', handleKeydown);
			document.body.style.overflow = previousOverflow;
			previouslyFocused?.focus();
		}
	};
}
