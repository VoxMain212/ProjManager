(() => {
  const layout = document.querySelector('.layout');
  if (!layout) return;

  // Without JS the navigation remains in the normal page flow.
  const sidebar = document.querySelector('#sidebar');
  const main = document.querySelector('main');
  const toggle = document.querySelector('.toggle-nav');
  const closeNav = document.querySelector('.close-nav');
  const backdrop = document.querySelector('.backdrop');
  const mobile = matchMedia('(max-width: 900px)');
  const menu = document.querySelector('.create');
  const search = document.querySelector('.global-search input');

  function setNav(visible, moveFocus = true) {
    const modal = mobile.matches && visible;
    sidebar.hidden = !visible;
    closeNav.hidden = !mobile.matches;
    backdrop.hidden = !modal;
    main.inert = modal;
    toggle.setAttribute('aria-expanded', String(visible));
    if (moveFocus) {
      if (modal) closeNav.focus();
      else if (!visible) toggle.focus();
    }
  }

  layout.classList.add('enhanced');
  toggle.hidden = false;
  setNav(!mobile.matches, false);
  mobile.addEventListener('change', () => setNav(!mobile.matches, false));
  toggle.addEventListener('click', () => setNav(sidebar.hidden));
  closeNav.addEventListener('click', () => setNav(false));
  backdrop.addEventListener('click', () => setNav(false));

  document.addEventListener('click', event => {
    if (!menu.contains(event.target)) menu.open = false;
  });
  document.addEventListener('focusin', event => {
    if (!menu.contains(event.target)) menu.open = false;
  });
  search.setAttribute('aria-keyshortcuts', '/');
  document.querySelector('.global-search kbd').hidden = false;
  document.addEventListener('keydown', event => {
    if (event.defaultPrevented || event.isComposing || document.querySelector('dialog[open]')) return;
    if (event.key === 'Escape') {
      if (menu.open) {
        menu.open = false;
        menu.querySelector('summary').focus();
      } else if (main.inert) setNav(false);
    }
    if (event.key !== '/' || event.metaKey || event.altKey || event.ctrlKey || main.inert) return;
    if (event.target.closest('input, textarea, select, [contenteditable]')) return;
    event.preventDefault();
    search.focus();
    search.select();
  });

  // Preserve only the branch ids, never the displayed names or file paths.
  document.querySelectorAll('[data-client]').forEach(branch => {
    const key = 'pm:branch:' + branch.dataset.client;
    try {
      if (sessionStorage.getItem(key)) branch.open = true;
    } catch { return; }
    branch.addEventListener('toggle', () => {
      try {
        if (branch.open) sessionStorage.setItem(key, '1');
        else sessionStorage.removeItem(key);
      } catch { /* Private mode can disallow writes. */ }
    });
  });

  const filter = document.querySelector('#filter-clients');
  if (filter) {
    const rows = [...document.querySelectorAll('#client-rows tr')];
    const empty = document.querySelector('#filter-empty');
    const normalize = text => text.trim().toLowerCase().replaceAll('ё', 'е');
    const names = rows.map(row => normalize(row.cells[0].textContent));
    const apply = () => {
      const term = normalize(filter.value);
      rows.forEach((row, i) => { row.hidden = !names[i].includes(term); });
      empty.hidden = rows.some(row => !row.hidden);
    };
    filter.parentElement.hidden = false;
    filter.addEventListener('input', apply);
    window.addEventListener('pageshow', apply);
  }

  // Keep the table headings accessible when rows stack on small screens.
  document.querySelectorAll('table:not(.clients)').forEach(table => {
    const headers = [...table.querySelectorAll('thead th')];
    if (headers.length < 3 && !table.querySelector('details')) return;
    table.classList.add('stacked');
    table.querySelectorAll('tbody td:not(:first-child)').forEach(cell => {
      cell.dataset.title = headers[cell.cellIndex].textContent;
    });
  });

  const editor = document.querySelector('form[data-track-changes]');
  if (editor) {
    const state = () => new URLSearchParams(new FormData(editor)).toString();
    const initial = state();
    const warn = event => {
      if (state() === initial) return;
      event.preventDefault();
      event.returnValue = true;
    };
    const sync = () => {
      if (state() === initial) window.removeEventListener('beforeunload', warn);
      else window.addEventListener('beforeunload', warn);
    };
    editor.addEventListener('input', sync);
    editor.addEventListener('change', sync);
    editor.addEventListener('submit', () => window.removeEventListener('beforeunload', warn));
    window.addEventListener('pageshow', sync);
  }

  document.querySelectorAll('[data-copy]').forEach(button => {
    const label = button.textContent;
    let timer;
    button.setAttribute('aria-live', 'polite');
    button.addEventListener('click', async () => {
      const target = document.getElementById(button.dataset.copy);
      try {
        if (navigator.clipboard && window.isSecureContext) {
          await navigator.clipboard.writeText(target.textContent);
        } else {
          const area = document.createElement('textarea');
          area.value = target.textContent;
          area.style.cssText = 'position:fixed;inset:0;opacity:0';
          document.body.append(area);
          try {
            area.select();
            if (!document.execCommand('copy')) throw new Error('copy failed');
          } finally {
            area.remove();
            button.focus({preventScroll: true});
          }
        }
        button.textContent = 'Скопировано';
      } catch {
        button.textContent = 'Скопируйте путь вручную';
        window.getSelection()?.selectAllChildren(target);
      }
      clearTimeout(timer);
      timer = setTimeout(() => { button.textContent = label; }, 2500);
    });
  });
})();
