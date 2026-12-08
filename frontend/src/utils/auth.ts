import axios from 'axios';

const CSRF_COOKIE_NAME = 'connections_csrf';

export const getCsrfToken = (): string => {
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

let interceptorInstalled = false;

export const setupAxiosCsrf = (): void => {
    if (interceptorInstalled) return;
    interceptorInstalled = true;
    axios.interceptors.request.use((config) => {
        const method = (config.method || 'get').toUpperCase();
        if (method !== 'GET' && method !== 'HEAD' && method !== 'OPTIONS') {
            const csrfToken = getCsrfToken();
            if (csrfToken) {
                config.headers = config.headers || {};
                config.headers['X-CSRF-Token'] = csrfToken;
            }
        }
        return config;
    });
};
