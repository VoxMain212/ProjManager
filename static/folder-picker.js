(() => {
  const box = document.querySelector('[data-folders]');
  if (!box || !window.HTMLDialogElement || !window.fetch) return;
  const get = selector => box.querySelector(selector);
  const input = get('input');
  const dialog = get('dialog');
  const browse = get('[data-browse]');
  const back = get('[data-back]');
  const choose = get('[data-choose]');
  const filter = get('[data-filter]');
  const list = get('[data-list]');
  const path = get('[data-path]');
  const status = get('[role=status]');
  let request;
  let stack = [];

  function select(value) {
    input.value = value;
    input.dispatchEvent(new Event('change', { bubbles: true }));
    dialog.close();
    input.focus();
  }

  function add(text, onClick) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = text;
    button.addEventListener('click', onClick);
    list.append(button);
  }

  function render() {
    const page = stack.at(-1);
    const query = filter.value.trim().toLocaleLowerCase();
    const matches = text => text.toLocaleLowerCase().includes(query);
    back.hidden = stack.length <= 1;
    choose.hidden = !page.path;
    path.textContent = page.path || 'Общие папки';
    list.replaceChildren();
    let message = '';
    if (page.path) {
      for (const folder of page.folders) {
        if (matches(folder.name)) add(folder.name + '  ›', () => load(folder.token));
      }
      if (!page.folders.length) message = 'Нет доступных подпапок.';
      if (page.skipped) message += ' Показана часть папок. Можно вставить полный путь вручную.';
    } else {
      for (const root of page.roots) {
        const label = root.name === root.path ? root.path : root.name + ' · ' + root.path;
        if (matches(label)) add(label + '  ›', () => load(root.token));
      }
      if (!page.roots.length) {
        message = 'Общие папки не настроены. Вставьте сетевой путь в поле или попросите администратора подключить папки в project_folders.';
      }
      const recent = page.recent.filter(matches);
      if (recent.length) {
        const title = document.createElement('strong');
        title.textContent = 'Ранее сохранённые пути';
        list.append(title);
        for (const item of recent) add(item, () => select(item));
      }
    }
    status.textContent = query && !list.childElementCount ? 'Совпадений нет.' : message;
    filter.hidden = !(query || list.childElementCount);
    list.scrollTop = 0;
  }

  async function load(token) {
    if (request) request.abort();
    const current = new AbortController();
    request = current;
    const body = new URLSearchParams({csrfmiddlewaretoken: input.form.elements.csrfmiddlewaretoken.value});
    if (token) body.set('token', token);
    status.textContent = 'Открываем список…';
    list.inert = true;
    filter.disabled = true;
    choose.disabled = true;
    try {
      const response = await fetch(box.dataset.folders, {method: 'POST', body, signal: current.signal, mode: 'same-origin'});
      const data = await response.json();
      if (current.signal.aborted) return;
      if (!response.ok) {
        status.textContent = data.error || 'Не удалось получить список.';
        return;
      }
      stack.push(data);
      filter.value = '';
      render();
    } catch (error) {
      if (!current.signal.aborted) status.textContent = 'Список недоступен. Проверьте подключение и вход в программу.';
    } finally {
      if (current === request) {
        list.inert = false;
        filter.disabled = false;
        choose.disabled = false;
        if (!filter.hidden) filter.focus();
      }
    }
  }

  browse.hidden = false;
  browse.addEventListener('click', () => {
    stack = [];
    list.replaceChildren();
    path.textContent = '';
    filter.hidden = back.hidden = choose.hidden = true;
    dialog.showModal();
    load();
  });
  get('[data-close]').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => request?.abort());
  back.addEventListener('click', () => {
    request?.abort();
    stack.pop();
    filter.value = '';
    render();
  });
  choose.addEventListener('click', () => select(stack.at(-1).path));
  filter.addEventListener('input', render);
  filter.addEventListener('keydown', event => {
    if (event.key === 'Enter') {
      event.preventDefault();
      list.querySelector('button')?.focus();
    }
  });
})();
