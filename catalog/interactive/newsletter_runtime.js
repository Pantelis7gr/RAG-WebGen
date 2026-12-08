document.addEventListener('DOMContentLoaded', () => {
  const form = document.getElementById('newsletter-form');
  const emailInput = document.getElementById('newsletter-email');
  const msgEl = document.getElementById('newsletter-msg');

  if (!form || !emailInput || !msgEl) return;

  form.addEventListener('submit', (e) => {
    e.preventDefault();
    const email = emailInput.value.trim();

    msgEl.classList.remove('text-red-600', 'text-green-600', 'text-gray-600');

    if (!email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      msgEl.textContent = 'Please enter a valid email address.';
      msgEl.classList.add('text-red-600');
      emailInput.focus();
      return;
    }

    msgEl.textContent = `Subscribed! Confirmation sent to ${email}.`;
    msgEl.classList.add('text-green-600');
    form.reset();
  });
});