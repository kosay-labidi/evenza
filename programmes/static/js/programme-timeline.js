(() => {
  document.querySelectorAll('[data-programme-panel]').forEach(root => {
    const timeline = root.querySelector('[data-programme-timeline]');
    const viewport = root.querySelector('.programme-timeline-viewport');
    const start = root.querySelector('[data-programme-start]');
    const end = root.querySelector('[data-programme-end]');
    const searchInput = root.querySelector('.programme-search');
    const searchStatus = root.querySelector('[data-programme-search-status]');
    const searchMessage = root.querySelector('[data-programme-search-message]');
    const searchSpinner = root.querySelector('[data-programme-search-spinner]');
    const emptyPeriod = root.querySelector('[data-programme-empty-period]');
    const modal = root.querySelector('[data-programme-modal]');
    const confirmModal = root.querySelector('[data-programme-confirm]');
    const form = root.querySelector('[data-programme-form]');
    let items = [...root.querySelectorAll('.programme-item')];
    let activeItem = null;
    let hasFiltered = false;
    let acceptedStart = start.value, acceptedEnd = end.value;
    let searchTimer = null;
    let searchController = null;
    let searchRequestId = 0;
    let searchActive = false;
    let searchPending = false;
    let searchMatches = null;
    let searchError = '';

    const error = (element, message) => { if (element) { element.textContent = message; element.hidden = !message; } };
    const dateCandidates = () => items.filter(item => item.dataset.localDate >= start.value && item.dataset.localDate <= end.value);
    const setSearchStatus = (message, loading = false) => {
      if (!searchStatus || !searchMessage) return;
      searchMessage.textContent = message;
      searchStatus.hidden = !message;
      if (searchSpinner) searchSpinner.hidden = !loading;
    };
    const renderItems = () => {
      const candidates = dateCandidates();
      const query = searchInput ? searchInput.value.trim() : '';
      const noDateCandidates = candidates.length === 0 && (hasFiltered || query.length > 0);

      if (noDateCandidates) {
        items.forEach(item => { item.hidden = true; });
        viewport.hidden = true;
        if (emptyPeriod) {
          emptyPeriod.hidden = false;
          setSearchStatus('');
        } else {
          setSearchStatus('Aucun programme dans cette période');
        }
        return;
      }
      if (emptyPeriod) emptyPeriod.hidden = true;

      if (searchActive && searchPending) {
        items.forEach(item => { item.hidden = true; });
        viewport.hidden = true;
        setSearchStatus('Recherche en cours…', true);
        return;
      }
      if (searchActive && searchError) {
        const candidateSet = new Set(candidates);
        items.forEach(item => { item.hidden = !candidateSet.has(item); });
        viewport.hidden = false;
        setSearchStatus(searchError);
        return;
      }
      if (searchActive && searchMatches) {
        const visibleItems = candidates.filter(item => searchMatches.has(Number(item.dataset.programmeId)));
        const visibleSet = new Set(visibleItems);
        items.forEach(item => { item.hidden = !visibleSet.has(item); });
        viewport.hidden = visibleItems.length === 0;
        setSearchStatus(visibleItems.length ? '' : 'Aucun programme correspondant à votre recherche');
        return;
      }

      const candidateSet = new Set(candidates);
      items.forEach(item => { item.hidden = !candidateSet.has(item); });
      viewport.hidden = false;
      setSearchStatus('');
    };
    const filter = (markFiltered = false) => {
      const candidateStart = start.value, candidateEnd = end.value;
      if (candidateStart > candidateEnd) {
        start.value = acceptedStart; end.value = acceptedEnd;
        return false;
      }
      if (markFiltered) hasFiltered = true;
      acceptedStart = candidateStart; acceptedEnd = candidateEnd;
      renderItems();
      return true;
    };
    const cancelSearch = () => {
      if (searchTimer !== null) { clearTimeout(searchTimer); searchTimer = null; }
      searchRequestId += 1;
      if (searchController) { searchController.abort(); searchController = null; }
    };
    const scheduleSearch = () => {
      if (searchTimer !== null) { clearTimeout(searchTimer); searchTimer = null; }
      if (searchController) { searchController.abort(); searchController = null; }
      const requestId = ++searchRequestId;
      const question = searchInput ? searchInput.value.trim() : '';
      searchActive = Boolean(question);
      searchPending = Boolean(question);
      searchMatches = null;
      searchError = '';
      if (!question) {
        searchPending = false;
        renderItems();
        return;
      }
      renderItems();
      if (!dateCandidates().length) return;
      searchTimer = setTimeout(() => {
        searchTimer = null;
        runSearch(question, requestId);
      }, 500);
    };
    const runSearch = async (question, requestId) => {
      const candidates = dateCandidates();
      if (!candidates.length) { searchPending = false; renderItems(); return; }
      const candidateIds = candidates.map(item => Number(item.dataset.programmeId));
      const eventId = Number(root.dataset.eventId);
      const csrfField = root.querySelector('[data-programme-csrf] [name="csrfmiddlewaretoken"]')
        || root.querySelector('[name="csrfmiddlewaretoken"]');
      if (!Number.isSafeInteger(eventId) || !root.dataset.programmeSearchUrl || !csrfField || !csrfField.value
          || candidateIds.some(id => !Number.isSafeInteger(id))) {
        searchPending = false;
        searchError = 'La recherche est momentanément indisponible. Réessayez.';
        renderItems();
        return;
      }

      const controller = new AbortController();
      searchController = controller;
      try {
        const response = await fetch(root.dataset.programmeSearchUrl, {
          method: 'POST',
          credentials: 'same-origin',
          headers: {
            'Content-Type': 'application/json',
            'Accept': 'application/json',
            'X-CSRFToken': csrfField.value,
          },
          body: JSON.stringify({
            question,
            event_id: eventId,
            seance_ids: candidateIds,
            date_debut: start.value,
            date_fin: end.value,
          }),
          signal: controller.signal,
        });
        if (requestId !== searchRequestId) return;
        if (!response.ok) {
          searchPending = false;
          searchError = response.status === 429
            ? 'Trop de recherches en peu de temps. Réessayez dans un instant.'
            : 'La recherche est momentanément indisponible. Réessayez.';
          renderItems();
          return;
        }
        const data = await response.json();
        if (requestId !== searchRequestId) return;
        if (!data || !Array.isArray(data.seance_ids)) throw new Error('Invalid search response');
        const candidateSet = new Set(candidateIds);
        searchMatches = new Set(data.seance_ids.filter(id => Number.isSafeInteger(id) && candidateSet.has(id)));
        searchPending = false;
        renderItems();
      } catch (exception) {
        if (exception.name === 'AbortError' || requestId !== searchRequestId) return;
        searchPending = false;
        searchError = 'La recherche est momentanément indisponible. Réessayez.';
        renderItems();
      } finally {
        if (requestId === searchRequestId) searchController = null;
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
    [start, end].forEach(input => input.addEventListener('input', () => {
      filter(true);
      scheduleSearch();
    }));
    if (searchInput) searchInput.addEventListener('input', scheduleSearch);
    root.querySelector('[data-programme-reset]').addEventListener('click', () => {
      start.value = start.defaultValue; end.value = end.defaultValue; hasFiltered = false;
      filter();
      scheduleSearch();
    });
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
          item.dataset.programmeId = data.seance.id;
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
        closeModal(); filter(); scheduleSearch();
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
        filter(); scheduleSearch();
      });
    }
    filter();
  });
})();