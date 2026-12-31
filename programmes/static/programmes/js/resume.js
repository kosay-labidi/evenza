(() => {
  document.querySelectorAll('[data-summary-open]').forEach(openButton => {
    const modal = document.querySelector('[data-programme-summary-modal]');
    if (!modal) return;
    const language = modal.querySelector('[data-summary-language]');
    const generate = modal.querySelector('[data-summary-generate]');
    const status = modal.querySelector('[data-summary-status]');
    const spinner = modal.querySelector('[data-summary-spinner]');
    const message = modal.querySelector('[data-summary-message]');
    const result = modal.querySelector('[data-summary-result]');
    const csrf = modal.querySelector('[name=csrfmiddlewaretoken]').value;
    let busy = false;

    const close = () => { if (!busy) modal.hidden = true; };
    const reset = () => {
      result.hidden = true;
      result.textContent = '';
      result.removeAttribute('dir');
      status.hidden = true;
      message.textContent = '';
    };
    openButton.addEventListener('click', () => {
      reset();
      modal.hidden = false;
      language.focus();
    });
    modal.querySelectorAll('[data-summary-close]').forEach(button => button.addEventListener('click', close));
    modal.addEventListener('click', event => { if (event.target === modal) close(); });
    generate.addEventListener('click', async () => {
      if (busy) return;
      busy = true;
      generate.disabled = true;
      language.disabled = true;
      result.hidden = true;
      status.hidden = false;
      spinner.hidden = false;
      message.textContent = 'Génération du résumé…';
      try {
        const response = await fetch(openButton.dataset.summaryUrl, {
          method: 'POST',
          headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrf, 'X-Requested-With': 'XMLHttpRequest'},
          body: JSON.stringify({language: language.value}),
          credentials: 'same-origin'
        });
        const data = await response.json();
        if (!response.ok || typeof data.summary !== 'string' || !data.summary.trim()) {
          throw new Error(typeof data.error === 'string' ? data.error : 'Impossible de générer le résumé. Réessayez.');
        }
        status.hidden = true;
        message.textContent = '';
        result.textContent = data.summary;
        result.dir = data.language === 'ar' ? 'rtl' : 'ltr';
        result.lang = data.language;
        result.hidden = false;
      } catch (error) {
        spinner.hidden = true;
        message.textContent = error.message || 'Impossible de générer le résumé. Réessayez.';
      } finally {
        busy = false;
        generate.disabled = false;
        language.disabled = false;
        spinner.hidden = true;
      }
    });
  });
})();
