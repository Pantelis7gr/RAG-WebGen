document.addEventListener('DOMContentLoaded', () => {
  const countEl = document.getElementById('stock-count');
  const orderBtn = document.getElementById('stock-order-btn');
  const msgEl = document.getElementById('stock-msg');

  if (!countEl || !orderBtn) return;

  let count = parseInt(countEl.textContent, 10);
  if (isNaN(count) || count < 0) count = 10;
  countEl.textContent = count;

  if (count === 0) {
    orderBtn.disabled = true;
    if (msgEl) msgEl.textContent = 'Out of stock.';
  }

  orderBtn.addEventListener('click', () => {
    if (count <= 0) return;

    count -= 1;
    countEl.textContent = count;

    if (count === 0) {
      orderBtn.disabled = true;
      if (msgEl) msgEl.textContent = 'Order placed! All units are now reserved.';
    } else if (msgEl) {
      msgEl.textContent = `Order confirmed! ${count} remaining.`;
    }
  });
});