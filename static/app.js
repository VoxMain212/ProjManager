document.addEventListener('click', async (event) => {
  const button = event.target.closest('[data-copy]');
  if (!button) return;
  const value = document.getElementById(button.dataset.copy).textContent;
  try { await navigator.clipboard.writeText(value); button.textContent = 'Скопировано'; }
  catch { button.textContent = 'Скопируйте путь вручную'; }
});
