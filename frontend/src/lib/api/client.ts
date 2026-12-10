import { API_BASE_URL } from '#lib/utils/formatting.ts';

const CSRF_COOKIE_NAMES = ['__Host-connections_csrf', 'connections_csrf'];

type AuthInvalidatedHandler = (status: number, detail: string) => void;
let authInvalidatedHandler: AuthInvalidatedHandler | null = null;

export function setAuthInvalidatedHandler(handler: AuthInvalidatedHandler) {
	authInvalidatedHandler = handler;
}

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
	const map = new Map<string, string>();
	for (const cookie of cookies) {
		const eqIdx = cookie.indexOf('=');
		if (eqIdx === -1) continue;
		const name = cookie.slice(0, eqIdx);
		const rawVal = cookie.slice(eqIdx + 1);
		if (CSRF_COOKIE_NAMES.includes(name)) {
			try {
				map.set(name, decodeURIComponent(rawVal));
			} catch {
				map.set(name, rawVal);
			}
		}
	}
	for (const candidate of CSRF_COOKIE_NAMES) {
		const val = map.get(candidate);
		if (val) return val;
	}
	return '';
};

export const buildHeaders = (
	method: string,
	extra?: Record<string, string>
): Record<string, string> => {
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

async function parseErrorResponse(res: Response): Promise<ApiError> {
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
	return new ApiError(res.status, detail, parsed);
}

function isCsrfError(err: ApiError): boolean {
	return err.status === 403 && err.detail.toLowerCase().includes('csrf');
}

function isGlobalAuthFailure(path: string, err: ApiError): boolean {
	if (path.startsWith('/auth/')) return false;
	if (err.status === 401) return true;
	if (err.status === 403 && err.detail === 'Account is not authorized') return true;
	return false;
}

async function refreshCsrfCookie(): Promise<void> {
	try {
		await fetch(`${API_BASE_URL}/auth/me`, {
			method: 'GET',
			credentials: 'include'
		});
	} catch {
		// best effort
	}
}

function buildUrl(path: string, params?: Record<string, string | number | undefined>): string {
	let url = `${API_BASE_URL}${path}`;
	if (params) {
		const sp = new URLSearchParams();
		for (const [k, v] of Object.entries(params)) {
			if (v !== undefined && v !== '') {
				sp.set(k, String(v));
			}
		}
		const qs = sp.toString();
		if (qs) url += `?${qs}`;
	}
	return url;
}

function createCombinedSignal(signal?: AbortSignal, timeoutMs?: number): AbortSignal | undefined {
	if (!timeoutMs || typeof AbortSignal === 'undefined' || !('timeout' in AbortSignal)) {
		return signal;
	}
	const timeoutSignal = AbortSignal.timeout(timeoutMs);
	if (!signal) return timeoutSignal;
	if ('any' in AbortSignal) {
		return AbortSignal.any([signal, timeoutSignal]);
	}
	return signal;
}

export function formatClientError(err: unknown, fallback: string): string {
	if (err instanceof ApiError) {
		return err.detail || fallback;
	}
	if (err instanceof DOMException && err.name === 'TimeoutError') {
		return 'Request timed out. Please try again.';
	}
	if (err instanceof TypeError) {
		return 'Network error. Please check your connection and try again.';
	}
	if (err instanceof Error && err.message) {
		return err.message;
	}
	return fallback;
}

async function performFetch(
	path: string,
	options: {
		method?: string;
		body?: unknown;
		params?: Record<string, string | number | undefined>;
		signal?: AbortSignal;
		timeoutMs?: number;
		skipAuthNotify?: boolean;
	} = {}
): Promise<Response> {
	const method = (options.method || 'GET').toUpperCase();
	const url = buildUrl(path, options.params);
	const isMutation = method !== 'GET' && method !== 'HEAD' && method !== 'OPTIONS';

	const execute = async () => {
		const headers = buildHeaders(
			method,
			options.body !== undefined ? { 'Content-Type': 'application/json' } : undefined
		);
		return fetch(url, {
			method,
			headers,
			credentials: 'include',
			signal: createCombinedSignal(options.signal, options.timeoutMs),
			body: options.body !== undefined ? JSON.stringify(options.body) : undefined
		});
	};

	let res = await execute();
	if (!res.ok) {
		let err = await parseErrorResponse(res);
		if (isMutation && isCsrfError(err)) {
			await refreshCsrfCookie();
			res = await execute();
			if (res.ok) return res;
			err = await parseErrorResponse(res);
		}
		if (!options.skipAuthNotify && isGlobalAuthFailure(path, err)) {
			authInvalidatedHandler?.(err.status, err.detail);
		}
		throw err;
	}

	return res;
}

export async function apiRequest<T>(
	path: string,
	options: {
		method?: string;
		body?: unknown;
		params?: Record<string, string | number | undefined>;
		signal?: AbortSignal;
		timeoutMs?: number;
		skipAuthNotify?: boolean;
	} = {}
): Promise<T> {
	const res = await performFetch(path, {
		timeoutMs: 30_000,
		...options
	});
	return (await res.json()) as T;
}

export async function apiStreamFetch(
	path: string,
	options: {
		method?: string;
		body?: unknown;
		signal?: AbortSignal;
	} = {}
): Promise<Response> {
	return performFetch(path, {
		method: options.method || 'POST',
		body: options.body,
		signal: options.signal
	});
}
