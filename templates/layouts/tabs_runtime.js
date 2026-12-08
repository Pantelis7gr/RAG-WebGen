document.querySelectorAll('[role="tab"]').forEach((tab) => {
  tab.addEventListener('click', () => {
    const list = tab.closest('[role="tablist"]');
    const container = list.parentElement.parentElement;
    list.querySelectorAll('[role="tab"]').forEach((t) => {
      t.setAttribute('aria-selected', 'false');
      t.classList.remove(
        'border-blue-600', 'border-indigo-600', 'border-teal-600', 'border-rose-600',
        'text-blue-600', 'text-indigo-600', 'text-teal-600', 'text-rose-600'
      );
      t.classList.add('border-transparent', '{{INACTIVE_TAB_TEXT}}');
    });
    tab.setAttribute('aria-selected', 'true');
    tab.classList.remove('border-transparent', '{{INACTIVE_TAB_TEXT}}');
    tab.classList.add('border-{{ACCENT}}-600', 'text-{{ACCENT}}-600');
    container.querySelectorAll('[role="tabpanel"]').forEach((p) => p.classList.add('hidden'));
    const target = document.getElementById(tab.dataset.tabTarget);
    if (target) target.classList.remove('hidden');
  });
});