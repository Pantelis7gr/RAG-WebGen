document.addEventListener('DOMContentLoaded', () => {
  const root = document.getElementById('task-widget');
  if (!root) return;

  const $ = (id) => document.getElementById(id);
  const modal = $('task-modal');
  const modalTitle = $('modal-title');
  const form = $('task-form');
  const taskIdInput = $('task-id');
  const titleInput = $('task-title');
  const priorityInput = $('task-priority');
  const dueInput = $('task-due-date');
  const categoryInput = $('task-category');
  const formError = $('form-error');
  const taskList = $('task-list');
  const emptyState = $('empty-state');
  const searchInput = $('search-input');
  const categoryFilter = $('category-filter');
  const statusFilters = $('status-filters');
  const addTaskBtn = $('add-task-btn');
  const cancelBtn = $('cancel-task-btn');

  // Each generated page keeps its own tasks (file:// pages share one localStorage origin).
  const STORAGE_KEY = `taskManager:${location.pathname}`;
  const PRIORITIES = ['High', 'Medium', 'Low'];
  const PRIORITY_STYLES = {
    High: 'bg-rose-100 text-rose-700 dark:bg-rose-500/20 dark:text-rose-300',
    Medium: 'bg-amber-100 text-amber-700 dark:bg-amber-500/20 dark:text-amber-300',
    Low: 'bg-emerald-100 text-emerald-700 dark:bg-emerald-500/20 dark:text-emerald-300',
  };

  const categories = [];
  (root.dataset.categories || '')
    .split(',')
    .map((c) => c.trim())
    .filter(Boolean)
    .forEach((c) => {
      if (!categories.some((x) => x.toLowerCase() === c.toLowerCase()) && categories.length < 6) {
        categories.push(c);
      }
    });
  if (categories.length === 0) categories.push('General', 'Important', 'Later');

  categories.forEach((name) => {
    categoryFilter.add(new Option(name, name));
    categoryInput.add(new Option(name, name));
  });

  const isoDate = (offsetDays) => {
    const d = new Date();
    d.setDate(d.getDate() + offsetDays);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  };

  const loadTasks = () => {
    let stored = null;
    try {
      stored = JSON.parse(localStorage.getItem(STORAGE_KEY));
    } catch (_) {
      stored = null;
    }
    if (Array.isArray(stored)) return stored;

    // First visit: seed the board with the sample tasks provided for this page.
    return [1, 2, 3]
      .map((n) => (root.getAttribute(`data-seed-${n}`) || '').trim())
      .filter(Boolean)
      .map((title, i) => ({
        id: `seed-${i + 1}`,
        title,
        priority: PRIORITIES[i % PRIORITIES.length],
        dueDate: isoDate(i * 3 + 2),
        category: categories[i % categories.length],
        completed: i === 2,
      }));
  };

  let tasks = loadTasks();
  let currentFilter = 'all';
  let currentCategory = 'all';

  const saveToStorage = () => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(tasks));
    } catch (_) {
      /* storage may be unavailable (private mode); the board still works in memory */
    }
  };

  const escapeHtml = (str) =>
    String(str).replace(/[&<>'"]/g, (ch) => ({
      '&': '&amp;',
      '<': '&lt;',
      '>': '&gt;',
      "'": '&#39;',
      '"': '&quot;',
    }[ch]));

  const todayIso = isoDate(0);

  // ---- modal -------------------------------------------------------------
  const openModal = (task) => {
    form.reset();
    formError.classList.add('hidden');
    taskIdInput.value = task ? task.id : '';
    modalTitle.textContent = task ? 'Edit Task' : 'Add New Task';
    if (task) {
      titleInput.value = task.title || '';
      priorityInput.value = task.priority || 'Medium';
      dueInput.value = task.dueDate || '';
      if (![...categoryInput.options].some((o) => o.value === task.category)) {
        categoryInput.add(new Option(task.category || 'General', task.category || 'General'));
      }
      categoryInput.value = task.category || categories[0];
    }
    modal.classList.remove('hidden');
    modal.classList.add('flex');
    titleInput.focus();
  };

  const closeModal = () => {
    modal.classList.add('hidden');
    modal.classList.remove('flex');
    form.reset();
    taskIdInput.value = '';
    formError.classList.add('hidden');
    addTaskBtn.focus();
  };

  window.openModal = () => openModal(null);
  window.closeModal = closeModal;

  addTaskBtn.addEventListener('click', () => openModal(null));
  cancelBtn.addEventListener('click', (e) => {
    e.preventDefault();
    closeModal();
  });
  modal.addEventListener('click', (e) => {
    if (e.target === modal) closeModal();
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !modal.classList.contains('hidden')) closeModal();
  });

  // ---- rendering ---------------------------------------------------------
  const render = () => {
    const term = (searchInput.value || '').trim().toLowerCase();
    const filtered = tasks
      .filter((t) => (currentFilter === 'completed' ? t.completed : currentFilter === 'active' ? !t.completed : true))
      .filter((t) => currentCategory === 'all' || t.category === currentCategory)
      .filter((t) => (t.title || '').toLowerCase().includes(term));

    const total = tasks.length;
    const done = tasks.filter((t) => t.completed).length;
    const pct = total > 0 ? Math.round((done / total) * 100) : 0;
    $('total-count').textContent = total;
    $('completed-count').textContent = done;
    $('progress-percent').textContent = `${pct}%`;
    $('progress-bar').style.width = `${pct}%`;

    emptyState.classList.toggle('hidden', filtered.length > 0);

    taskList.innerHTML = '';
    filtered.forEach((task) => {
      const overdue = !task.completed && task.dueDate && task.dueDate < todayIso;
      const card = document.createElement('article');
      card.className =
        'task-card flex flex-col gap-3 rounded-xl border border-gray-200 bg-white p-4 shadow-xs dark:border-gray-800 dark:bg-gray-900';
      card.dataset.id = task.id;
      card.dataset.completed = String(!!task.completed);
      card.innerHTML = `
        <div class="flex items-start gap-3">
          <button type="button" data-action="toggle" aria-label="${task.completed ? 'Mark as active' : 'Mark as completed'}"
            class="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full border text-xs ${
              task.completed
                ? 'border-indigo-600 bg-indigo-600 text-white'
                : 'border-gray-300 text-transparent dark:border-gray-600'
            }">✓</button>
          <div class="min-w-0 flex-1">
            <h4 class="task-title break-words font-medium ${
              task.completed ? 'text-gray-400 line-through dark:text-gray-500' : 'text-gray-900 dark:text-white'
            }">${escapeHtml(task.title)}</h4>
            <div class="mt-2 flex flex-wrap items-center gap-2 text-xs">
              <span class="rounded-full px-2 py-0.5 font-medium ${PRIORITY_STYLES[task.priority] || PRIORITY_STYLES.Medium}">${escapeHtml(task.priority || 'Medium')}</span>
              ${task.category ? `<span class="rounded-full bg-indigo-600/10 px-2 py-0.5 font-medium text-indigo-600">${escapeHtml(task.category)}</span>` : ''}
              <span class="${overdue ? 'font-medium text-red-600' : 'text-gray-500 dark:text-gray-400'}">Due: ${escapeHtml(task.dueDate || 'N/A')}</span>
            </div>
          </div>
        </div>
        <div class="flex items-center justify-end gap-2">
          <button type="button" data-action="edit" class="rounded px-3 py-1 text-xs font-medium text-indigo-600 hover:bg-indigo-50 dark:hover:bg-gray-800">Edit</button>
          <button type="button" data-action="delete" class="rounded px-3 py-1 text-xs font-medium text-red-600 hover:bg-red-50 dark:hover:bg-gray-800">Delete</button>
        </div>`;
      taskList.appendChild(card);
    });
  };
  window.renderTasks = render;

  // ---- events ------------------------------------------------------------
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    const title = titleInput.value.trim();
    if (!title) {
      formError.textContent = 'Task title cannot be empty.';
      formError.classList.remove('hidden');
      titleInput.focus();
      return;
    }
    const data = {
      title,
      priority: priorityInput.value || 'Medium',
      dueDate: dueInput.value || '',
      category: categoryInput.value || '',
    };
    const editId = taskIdInput.value;
    if (editId) {
      tasks = tasks.map((t) => (String(t.id) === editId ? { ...t, ...data } : t));
    } else {
      tasks.push({ id: `t-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`, completed: false, ...data });
    }
    saveToStorage();
    render();
    closeModal();
  });

  taskList.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-action]');
    const card = e.target.closest('[data-id]');
    if (!btn || !card) return;
    const id = card.dataset.id;

    if (btn.dataset.action === 'toggle') {
      tasks = tasks.map((t) => (String(t.id) === id ? { ...t, completed: !t.completed } : t));
    } else if (btn.dataset.action === 'edit') {
      const task = tasks.find((t) => String(t.id) === id);
      if (task) openModal(task);
      return;
    } else if (btn.dataset.action === 'delete') {
      tasks = tasks.filter((t) => String(t.id) !== id);
    }
    saveToStorage();
    render();
  });

  statusFilters.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-filter]');
    if (!btn) return;
    currentFilter = btn.dataset.filter || 'all';
    statusFilters.querySelectorAll('[data-filter]').forEach((b) => {
      const active = b === btn;
      b.setAttribute('aria-pressed', String(active));
      // remove both light/dark-mapped neutral text classes so they never fight text-white
      b.classList.remove('text-gray-700', 'text-gray-300', 'dark:text-gray-300');
      b.classList.toggle('bg-indigo-600', active);
      b.classList.toggle('text-white', active);
      if (!active) b.classList.add('text-gray-700', 'dark:text-gray-300');
    });
    render();
  });

  searchInput.addEventListener('input', render);
  categoryFilter.addEventListener('change', () => {
    currentCategory = categoryFilter.value;
    render();
  });

  render();
});
