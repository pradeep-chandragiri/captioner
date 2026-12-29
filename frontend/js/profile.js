(() => {
    'use strict';

    const {
        API_BASE,
        USE_MOCK,
        ENDPOINTS
    } = window.APP_CONFIG;

    const $ = id => document.getElementById(id);

    const form = $('passwordForm');
    const current = $('current');
    const next = $('next');
    const button = $('save');
    const alertBox = $('alert');

    // Display success and error messages.
    const showAlert = (style, message) => {
        alertBox.className = `alert alert-${style} py-2 small`;
        alertBox.textContent = message;
        alertBox.classList.remove('d-none');
    };

    const hideAlert = () => {
        alertBox.classList.add('d-none');
        alertBox.textContent = '';
    };

    // Common API request handler.
    const request = async (endpoint, options = {}) => {
        const response = await fetch(
            API_BASE + endpoint, {
                credentials: 'same-origin',
                ...options
            }
        );

        const data = await response.json().catch(() => ({}));

        if (response.status === 401) {
            window.location.assign('login.html');
            throw new Error('Authentication required.');
        }

        if (!response.ok || !data.success) {
            throw new Error(
                data.message || 'Request failed. Try again.'
            );
        }

        return data;
    };

    const errorText = error =>
        error instanceof TypeError ?
        'Can’t reach the server. Try again.' :
        error.message;

    // Load user profile information.
    const loadProfile = async () => {
        try {
            const {
                user
            } = USE_MOCK
                ?
                {
                    user: {
                        email: 'user@example.com',
                        created_at: '2026-12-01T10:00:00',
                        caption_count: 1
                    }
                } :
                await request(ENDPOINTS.profile);

            $('email').textContent = user.email;

            const joinedDate = new Date(user.created_at);

            $('joined').textContent =
                `Member since ${joinedDate.toLocaleDateString(
          undefined,
          {
            month: 'long',
            year: 'numeric'
          }
        )}`;

            $('total').textContent = Number.isInteger(user.caption_count) ?
                user.caption_count :
                0;

        } catch (error) {
            $('email').textContent = 'Profile unavailable';

            showAlert(
                'danger',
                errorText(error)
            );
        }
    };

    // Password validation rules.
    const rules = new Map([
        [
            current,
            value => value.length > 0
        ],
        [
            next,
            value =>
            value.length >= 8 &&
            /[A-Za-z]/.test(value) &&
            /\d/.test(value) &&
            value !== current.value
        ]
    ]);

    const validate = input => {
        const valid = rules.get(input)(input.value);

        input.classList.toggle('is-invalid', !valid);

        input.setAttribute(
            'aria-invalid',
            String(!valid)
        );

        return valid;
    };

    // Validate fields while typing.
    rules.forEach((_, input) => {
        input.addEventListener('input', () => {
            if (input.classList.contains('is-invalid')) {
                validate(input);
            }

            if (input === current && next.value) {
                validate(next);
            }
        });
    });

    // Show or hide passwords.
    $('show').addEventListener('change', event => {
        const type = event.target.checked ?
            'text' :
            'password';

        current.type = type;
        next.type = type;
    });

    // Change password.
    form.addEventListener('submit', async event => {
        event.preventDefault();

        hideAlert();

        const invalid = [...rules.keys()].filter(
            input => !validate(input)
        );

        if (invalid.length) {
            invalid[0].focus();
            return;
        }

        button.disabled = true;
        button.textContent = 'Changing password…';

        try {
            if (USE_MOCK) {
                await new Promise(resolve =>
                    setTimeout(resolve, 700)
                );

            } else {
                await request(ENDPOINTS.password, {
                    method: 'PUT',

                    headers: {
                        'Content-Type': 'application/json'
                    },

                    body: JSON.stringify({
                        current_password: current.value,
                        new_password: next.value
                    })
                });
            }

            form.reset();

            current.type = 'password';
            next.type = 'password';

            rules.forEach((_, input) => {
                input.classList.remove('is-invalid');
                input.setAttribute('aria-invalid', 'false');
            });

            showAlert(
                'success',
                USE_MOCK ?
                'Password changed (demo mode).' :
                'Password changed successfully.'
            );

        } catch (error) {
            showAlert(
                'danger',
                errorText(error)
            );

        } finally {
            button.disabled = false;
            button.textContent = 'Change password';
        }
    });

    // Logout.
    $('logout').addEventListener('click', async () => {
        if (!USE_MOCK) {
            try {
                await request(
                    ENDPOINTS.logout, {
                        method: 'POST'
                    }
                );

            } catch (error) {
                showAlert(
                    'danger',
                    errorText(error)
                );

                return;
            }
        }

        window.location.assign('login.html');
    });

    // Initialize profile page.
    loadProfile();

})();