window.APP_CONFIG = Object.freeze({
    API_BASE: '/api',
    USE_MOCK: false,
    ENDPOINTS: {
        login: '/auth/login',
        register: '/auth/register',
        adminLogin: '/admin/login',
        logout: '/auth/logout',
        caption: '/captions',
        history: '/captions/history',
        metrics: '/metrics',
        profile: '/profile',
        password: '/profile/password',
        adminOverview: '/admin/overview',
        adminUsers: '/admin/users',
        adminImages: '/admin/images',
        adminHistory: '/admin/history',
        adminDatasets: '/admin/datasets',
        adminPerformance: '/admin/performance'
    },
    REDIRECTS: {
        login: 'dashboard.html',
        register: 'login.html',
        adminLogin: 'admin-dashboard.html'
    }
});

(() => {
    const nativeFetch = window.fetch.bind(window);
    window.fetch = (url, options = {}) => {

        const method = (options.method || 'GET').toUpperCase();

        if (method === 'GET' || !String(url).startsWith(window.APP_CONFIG.API_BASE)) return nativeFetch(url, options);

        const token = document.cookie.split('; ').find(c => c.startsWith('csrf_token='))?.slice('csrf_token='.length);

        const headers = new Headers(options.headers);
        if (token) headers.set('X-CSRF-Token', token);
        
        return nativeFetch(url, {
            ...options,
            headers
        });
    };
})();