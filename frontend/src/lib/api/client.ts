import { API_BASE_URL } from '#lib/utils/formatting.ts';

const CSRF_COOKIE_NAME = 'connections_csrf';

export class ApiError extends Error {
	status: number;
	detail: string;
	data?: Record<string, unknown>;

	constructor(status: number, detail: string, data?: Record<string, unknown>) {
		super(detail);
		this.name = 'ApiError';
		this.status = status;
		this.detail = detail;
		this.data = data;
	}
}

export const getCsrfToken = (): string => {
	if (typeof document === 'undefined') return '';
	const cookies = document.cookie ? document.cookie.split('; ') : [];
	for (const cookie of cookies) {
		const eqIdx = cookie.indexOf('=');
		if (eqIdx === -1) continue;
		const name = cookie.slice(0, eqIdx);
		if (name === CSRF_COOKIE_NAME) {
			return decodeURIComponent(cookie.slice(eqIdx + 1));
		}
	}
	return '';
};

export const buildHeaders = (method: string, extra?: Record<string, string>): Record<string, string> => {
	const headers: Record<string, string> = { ...extra };
	const upper = method.toUpperCase();
	if (upper !== 'GET' && upper !== 'HEAD' && upper !== 'OPTIONS') {
		const csrf = getCsrfToken();
		if (csrf) {
			headers['X-CSRF-Token'] = csrf;
		}
	}
	return headers;
};

export async function apiRequest<T>(
	path: string,
	options: {
		method?: string;
		body?: unknown;
		params?: Record<string, string | number | undefined>;
	} = {}
): Promise<T> {
	const method = options.method || 'GET';
	let url = `${API_BASE_URL}${path}`;
	if (options.params) {
		const sp = new URLSearchParams();
		for (const [k, v] of Object.entries(options.params)) {
			if (v !== undefined && v !== '') {
				sp.set(k, String(v));
			}
		}
		const qs = sp.toString();
		if (qs) url += `?${qs}`;
	}

	const headers = buildHeaders(
		method,
		options.body !== undefined ? { 'Content-Type': 'application/json' } : undefined
	);

	const res = await fetch(url, {
		method,
		headers,
		credentials: 'include',
		body: options.body !== undefined ? JSON.stringify(options.body) : undefined
	});

	if (!res.ok) {
		let detail = `Request failed (${res.status})`;
		let parsed: Record<string, unknown> | undefined;
		try {
			const data = await res.json();
			if (data && typeof data === 'object') {
				parsed = data as Record<string, unknown>;
			}
			if (typeof data?.detail === 'string') {
				detail = data.detail;
			}
		} catch {
			// ignore non-JSON error body
		}
		throw new ApiError(res.status, detail, parsed);
	}

	return (await res.json()) as T;
}
