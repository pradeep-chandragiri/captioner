(() => {
    'use strict';

    const {
        API_BASE,
        USE_MOCK,
        ENDPOINTS,
        REDIRECTS
    } = window.APP_CONFIG;
    
    const form = document.querySelector('[data-auth]');
    const type = form.dataset.auth;
    const alertBox = document.querySelector('.alert');
    const button = form.querySelector('[type="submit"]');
    const inputs = [...form.querySelectorAll('input')];
    const label = button.textContent;

    const rules = {
        email: v => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v.trim()),
        password: v => (type === 'register' ? v.length >= 8 && /[A-Za-z]/.test(v) && /\d/.test(v) : v.length > 0)
    };

    const validate = input => {
        const valid = rules[input.name](input.value);
        input.classList.toggle('is-invalid', !valid);
        input.setAttribute('aria-invalid', String(!valid));
        return valid;
    };

    const setLoading = loading => {
        button.disabled = loading;
        button.textContent = loading ? 'Please wait…' : label;
    };

    inputs.forEach(input => input.addEventListener('input', () => {
        if (input.classList.contains('is-invalid')) validate(input);
    }));

    form.addEventListener('submit', async event => {
        event.preventDefault();
        alertBox.classList.add('d-none');

        const invalid = inputs.filter(input => !validate(input));
        if (invalid.length) return invalid[0].focus();

        const payload = Object.fromEntries(new FormData(form));
        payload.email = payload.email.trim().toLowerCase();

        setLoading(true);
        try {
            if (USE_MOCK) {
                await new Promise(resolve => setTimeout(resolve, 700));
            } else {
                const response = await fetch(API_BASE + ENDPOINTS[type], {
                    method: 'POST',
                    credentials: 'same-origin',
                    headers: {
                        'Content-Type': 'application/json',
                        Accept: 'application/json'
                    },
                    body: JSON.stringify(payload)
                });
                const data = await response.json().catch(() => ({}));
                if (!response.ok || !data.success) {
                    throw new Error(data.message || 'Request failed. Check your details and try again.');
                }
            }
            window.location.assign(REDIRECTS[type]);
        } catch (error) {
            setLoading(false);
            alertBox.className = 'alert alert-danger py-2 small';
            alertBox.textContent = error instanceof TypeError ? 'Can’t reach the server. Try again.' : error.message;
        }
    });
})();