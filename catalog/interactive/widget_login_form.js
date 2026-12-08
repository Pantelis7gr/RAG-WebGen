document.addEventListener('DOMContentLoaded', () => {
  const form = document.getElementById('login-form');
  const emailInput = document.getElementById('login-email');
  const passwordInput = document.getElementById('login-password');
  const msgEl = document.getElementById('login-msg');

  if (!form || !emailInput || !passwordInput || !msgEl) return;

  form.addEventListener('submit', (e) => {
    e.preventDefault();

    const email = emailInput.value.trim();
    const password = passwordInput.value.trim();

    msgEl.classList.remove('text-red-600', 'text-green-600', 'text-gray-600');

    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      msgEl.textContent = 'Please enter a valid email address.';
      msgEl.classList.add('text-red-600');
      emailInput.focus();
      return;
    }

    if (password.length < 6) {
      msgEl.textContent = 'Password must be at least 6 characters.';
      msgEl.classList.add('text-red-600');
      passwordInput.focus();
      return;
    }

    msgEl.textContent = `Signed in as ${email}.`;
    msgEl.classList.add('text-green-600');
    form.reset();
  });
});