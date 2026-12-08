document.addEventListener('DOMContentLoaded', () => {
  let tasks = JSON.parse(localStorage.getItem('tasks')) || [];
  let currentFilter = 'all';

  const modal = document.getElementById('task-modal');
  const form = document.getElementById('task-form');
  const taskIdInput = document.getElementById('task-id');
  const formError = document.getElementById('form-error');
  const taskList = document.getElementById('task-list');
  const emptyState = document.getElementById('empty-state');
  const searchInput = document.getElementById('search-input');
  const statusFilters = document.getElementById('status-filters');
  const addTaskBtn = document.getElementById('add-task-btn');
  const cancelBtn = document.getElementById('cancel-task-btn');

  window.openModal = () => {
    if (modal) {
      modal.classList.remove('hidden');
      modal.classList.add('flex');
    }
  };

  window.closeModal = () => {
    if (modal) {
      modal.classList.add('hidden');
      modal.classList.remove('flex');
    }
    if (form) form.reset();
    if (taskIdInput) taskIdInput.value = '';
    if (formError) formError.classList.add('hidden');
  };

  if (addTaskBtn) {
    addTaskBtn.addEventListener('click', () => window.openModal());
  }

  if (cancelBtn) {
    cancelBtn.addEventListener('click', (e) => {
      e.preventDefault();
      window.closeModal();
    });
  }

  const saveToStorage = () => {
    localStorage.setItem('tasks', JSON.stringify(tasks));
  };

  const escapeHtml = (str) =>
    String(str).replace(/[&<>'"]/g, (tag) => ({
      '&': '&amp;',
      '<': '&lt;',
      '>': '&gt;',
      "'": '&#39;',
      '"': '&quot;',
    }[tag] || tag));

  window.renderTasks = () => {
    if (!taskList) return;

    const searchTerm = searchInput ? searchInput.value.toLowerCase() : '';
    const filtered = tasks
      .filter((task) => {
        if (currentFilter === 'completed') return task.completed;
        if (currentFilter === 'active') return !task.completed;
        return true;
      })
      .filter((task) => task.title.toLowerCase().includes(searchTerm));

    const total = tasks.length;
    const completedCount = tasks.filter((t) => t.completed).length;
    const pct = total > 0 ? Math.round((completedCount / total) * 100) : 0;

    const totalEl = document.getElementById('total-count');
    const compEl = document.getElementById('completed-count');
    const pctEl = document.getElementById('progress-percent');
    const progressBar = document.getElementById('progress-bar');

    if (totalEl) totalEl.textContent = total;
    if (compEl) compEl.textContent = completedCount;
    if (pctEl) pctEl.textContent = `${pct}%`;
    if (progressBar) progressBar.style.width = `${pct}%`;

    if (emptyState) {
      emptyState.classList.toggle('hidden', filtered.length > 0);
    }

    taskList.innerHTML = '';
    filtered.forEach((task) => {
      const card = document.createElement('div');
      card.className =
        'task-card flex items-center justify-between p-4 border border-gray-200 dark:border-gray-800 rounded-lg bg-white dark:bg-gray-900 shadow-xs mb-3';
      card.dataset.id = task.id;

      card.innerHTML = `
        <div class="flex items-center gap-3">
          <button type="button" data-action="toggle" class="size-5 rounded-full border border-gray-300 dark:border-gray-700 flex items-center justify-center ${
            task.completed ? 'bg-indigo-600 border-indigo-600 text-white' : ''
          }">
            ${task.completed ? '✓' : ''}
          </button>
          <div>
            <h4 class="font-medium text-gray-900 dark:text-white ${
              task.completed ? 'line-through text-gray-400' : ''
            }">${escapeHtml(task.title)}</h4>
            <span class="text-xs text-gray-500">Priority: ${escapeHtml(
              task.priority || 'Medium'
            )} | Due: ${escapeHtml(task.dueDate || 'N/A')}</span>
          </div>
        </div>
        <div class="flex items-center gap-2">
          <button type="button" data-action="edit" class="px-3 py-1 text-xs font-medium text-indigo-600 hover:bg-indigo-50 dark:hover:bg-gray-800 rounded">Edit</button>
          <button type="button" data-action="delete" class="px-3 py-1 text-xs font-medium text-red-600 hover:bg-red-50 dark:hover:bg-gray-800 rounded">Delete</button>
        </div>
      `;
      taskList.appendChild(card);
    });
  };

  if (form) {
    form.addEventListener('submit', (e) => {
      e.preventDefault();
      const title = (document.getElementById('task-title')?.value || '').trim();
      const priority = document.getElementById('task-priority')?.value || 'Medium';
      const dueDate = document.getElementById('task-due-date')?.value || '';
      const category = document.getElementById('task-category')?.value || '';

      if (!title) {
        if (formError) {
          formError.textContent = 'Task title cannot be empty';
          formError.classList.remove('hidden');
        }
        return;
      }

      const editId = taskIdInput ? taskIdInput.value : '';
      if (editId) {
        tasks = tasks.map((t) =>
          String(t.id) === String(editId)
            ? { ...t, title, priority, dueDate, category }
            : t
        );
      } else {
        tasks.push({
          id: Date.now().toString(),
          title,
          priority,
          dueDate,
          category,
          completed: false,
        });
      }

      saveToStorage();
      window.renderTasks();
      window.closeModal();
    });
  }

  if (taskList) {
    taskList.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-action]');
      const card = e.target.closest('[data-id]');
      if (!btn || !card) return;

      const action = btn.dataset.action;
      const taskId = card.dataset.id;

      if (action === 'toggle') {
        tasks = tasks.map((t) =>
          String(t.id) === String(taskId) ? { ...t, completed: !t.completed } : t
        );
        saveToStorage();
        window.renderTasks();
      } else if (action === 'edit') {
        const task = tasks.find((t) => String(t.id) === String(taskId));
        if (task) {
          if (taskIdInput) taskIdInput.value = task.id;
          if (document.getElementById('task-title'))
            document.getElementById('task-title').value = task.title || '';
          if (document.getElementById('task-priority'))
            document.getElementById('task-priority').value = task.priority || 'Medium';
          if (document.getElementById('task-due-date'))
            document.getElementById('task-due-date').value = task.dueDate || '';
          if (document.getElementById('task-category'))
            document.getElementById('task-category').value = task.category || '';
          window.openModal();
        }
      } else if (action === 'delete') {
        tasks = tasks.filter((t) => String(t.id) !== String(taskId));
        saveToStorage();
        window.renderTasks();
      }
    });
  }

  if (statusFilters) {
    statusFilters.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-filter]');
      if (!btn) return;
      currentFilter = btn.dataset.filter || 'all';

      statusFilters.querySelectorAll('[data-filter]').forEach((b) => {
        b.classList.remove('bg-indigo-600', 'text-white');
        b.classList.add(
          'bg-gray-100',
          'dark:bg-gray-800',
          'text-gray-700',
          'dark:text-gray-300'
        );
      });
      btn.classList.remove(
        'bg-gray-100',
        'dark:bg-gray-800',
        'text-gray-700',
        'dark:text-gray-300'
      );
      btn.classList.add('bg-indigo-600', 'text-white');

      window.renderTasks();
    });
  }

  if (searchInput) {
    searchInput.addEventListener('input', () => window.renderTasks());
  }

  window.renderTasks();
});