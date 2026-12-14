(() => {
  document.querySelectorAll('[data-programme-panel]').forEach(root => {
    const timeline = root.querySelector('[data-programme-timeline]');
    const start = root.querySelector('[data-programme-start]');
    const end = root.querySelector('[data-programme-end]');
    const modal = root.querySelector('[data-programme-modal]');
    const confirmModal = root.querySelector('[data-programme-confirm]');
    const form = root.querySelector('[data-programme-form]');
    let items = [...root.querySelectorAll('.programme-item')];
    let activeItem = null;
    let hasFiltered = false;
    const error = (element, message) => { if (element) { element.textContent = message; element.hidden = !message; } };
    let acceptedStart = start.value, acceptedEnd = end.value;

    const filter = (markFiltered = false) => {
      const candidateStart = start.value, candidateEnd = end.value;
      if (candidateStart > candidateEnd) {
        start.value = acceptedStart; end.value = acceptedEnd;
        return;
      }
      if (markFiltered) hasFiltered = true;
      acceptedStart = candidateStart; acceptedEnd = candidateEnd;
      items.forEach(item => { item.hidden = item.dataset.localDate < acceptedStart || item.dataset.localDate > acceptedEnd; });
      const emptyMessage = root.querySelector('[data-programme-empty-period]');
      if (emptyMessage) {
        const noMatches = hasFiltered && items.every(item => item.hidden);
        root.querySelector('.programme-timeline-viewport').hidden = noMatches;
        emptyMessage.hidden = !noMatches;
      }
    };
    const closeModal = () => { modal.hidden = true; error(root.querySelector('[data-programme-error]'), ''); };
    const bindItem = item => {
      const open = () => {
        activeItem = item;
        const title = root.querySelector('[data-programme-title]');
        if (title) {
          title.textContent = item.dataset.title;
          root.querySelector('[data-programme-date]').textContent = item.dataset.detailDate;
          root.querySelector('[data-programme-description]').textContent = item.dataset.description || 'Aucune description.';
        }
        if (form) {
          form.action = item.dataset.updateUrl;
          form.titre.value = item.dataset.title;
          form.description.value = item.dataset.description;
          form.date.value = item.dataset.localDate;
          root.querySelector('[data-programme-delete]').hidden = false;
        }
        modal.hidden = false;
      };
      item.querySelector('.programme-details').addEventListener('click', open);
      item.querySelector('.programme-title').addEventListener('click', open);
      item.addEventListener('click', event => { if (event.target === item) open(); });
    };
    const updateItem = (item, data) => {
      item.dataset.localDate = data.date;
      item.dataset.title = data.titre;
      item.dataset.description = data.description || '';
      item.dataset.detailDate = data.detail_date;
      item.querySelector('.programme-title').textContent = data.titre;
      item.querySelector('.programme-time').textContent = data.date_label;
    };
    const sortItems = () => { items.sort((a, b) => a.dataset.localDate.localeCompare(b.dataset.localDate)); items.forEach(item => timeline.appendChild(item)); };
    const showFormErrors = async response => {
      const data = await response.json().catch(() => ({}));
      const messages = Object.values(data.errors || {}).flat().map(entry => entry.message || entry).join(' ');
      error(root.querySelector('[data-programme-error]'), messages || 'Vérifiez les informations saisies.');
    };

    items.forEach(bindItem);
    [start, end].forEach(input => input.addEventListener('input', () => filter(true)));
    root.querySelector('[data-programme-reset]').addEventListener('click', () => { start.value = start.defaultValue; end.value = end.defaultValue; hasFiltered = false; filter(); });
    root.querySelectorAll('[data-close-modal], .programme-modal-close').forEach(button => button.addEventListener('click', closeModal));
    const create = root.querySelector('[data-programme-create]');
    if (create && form) create.addEventListener('click', () => {
      activeItem = null; form.reset();
      form.action = root.dataset.createUrl;
      form.date.value = start.defaultValue;
      root.querySelector('[data-programme-delete]').hidden = true;
      error(root.querySelector('[data-programme-error]'), '');
      modal.hidden = false;
    });
    if (form) {
      root.querySelector('[data-programme-clear]').addEventListener('click', () => { form.reset(); error(root.querySelector('[data-programme-error]'), ''); });
      form.addEventListener('submit', async event => {
        event.preventDefault();
        const response = await fetch(form.action, {method: 'POST', body: new FormData(form), headers: {'X-Requested-With': 'XMLHttpRequest'}});
        if (!response.ok) { await showFormErrors(response); return; }
        const data = await response.json();
        if (activeItem) updateItem(activeItem, data.seance);
        else {
          const item = document.createElement('li');
          item.className = 'programme-item';
          item.dataset.localDate = data.seance.date;
          item.dataset.title = data.seance.titre;
          item.dataset.description = data.seance.description || '';
          item.dataset.detailDate = data.seance.detail_date;
          item.dataset.updateUrl = root.dataset.updateUrlTemplate.replace('/0/', `/${data.seance.id}/`);
          item.dataset.deleteUrl = item.dataset.updateUrl.replace('/modifier/', '/supprimer/');
          item.innerHTML = '<button class="programme-title" type="button"></button><span class="programme-time"></span><button class="programme-details" type="button">Voir détails</button>';
          item.querySelector('.programme-title').textContent = data.seance.titre;
          item.querySelector('.programme-time').textContent = data.seance.date_label;
          timeline.appendChild(item); items.push(item); bindItem(item); sortItems();
        }
        closeModal(); filter();
      });
    }
    if (confirmModal) {
      root.querySelector('[data-programme-delete]').addEventListener('click', () => { confirmModal.hidden = false; });
      root.querySelector('[data-close-confirm]').addEventListener('click', () => { confirmModal.hidden = true; });
      root.querySelector('[data-programme-confirm-delete]').addEventListener('click', async () => {
        const csrf = form.querySelector('[name=csrfmiddlewaretoken]').value;
        const response = await fetch(activeItem.dataset.deleteUrl, {method: 'POST', body: new URLSearchParams({csrfmiddlewaretoken: csrf}), headers: {'X-Requested-With': 'XMLHttpRequest'}});
        if (!response.ok) { error(root.querySelector('[data-programme-delete-error]'), 'La suppression a échoué.'); return; }
        activeItem.remove(); items = items.filter(item => item !== activeItem); activeItem = null; confirmModal.hidden = true; closeModal();
      });
    }
    filter();
  });
})();
