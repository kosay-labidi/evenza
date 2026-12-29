/* Page « Recherche intelligente » : appelle l'API du module et n'affiche que les séances retenues. */
(() => {
  const form = document.querySelector('[data-recherche]');
  if (!form) return;
  const bouton = form.querySelector('[type="submit"]');
  const items = [...document.querySelectorAll('[data-resultats] > li')];
  const etat = document.querySelector('[data-etat]');
  const desactive = bouton.disabled;   // aucune clé configurée
  let controleur = null;

  const afficher = (message, chargement = false) => {
    etat.querySelector('[data-message]').textContent = message;
    etat.querySelector('[data-chargement]').hidden = !chargement;
    etat.hidden = !message;
  };
  const vider = () => {
    if (controleur) controleur.abort();
    controleur = null;
    bouton.disabled = desactive;
    items.forEach(item => { item.hidden = true; });
    afficher('');
  };

  form.addEventListener('input', vider);
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (desactive) return;
    vider();
    const question = form.question.value.trim();
    const debut = form.date_debut.value, fin = form.date_fin.value;
    if (!question) return afficher('Saisissez une question.');
    if (debut >= fin) return afficher('La date de début doit précéder la date de fin.');
    const candidates = items.filter(item => item.dataset.date >= debut && item.dataset.date <= fin);
    if (!candidates.length) return afficher('Aucune séance dans cette période.');
    if (candidates.length > Number(form.dataset.max)) return afficher(`Trop de séances (${candidates.length}) : réduisez la période.`);

    const demande = controleur = new AbortController();
    bouton.disabled = true;
    afficher('Recherche en cours…', true);
    try {
      const reponse = await fetch(form.dataset.url, {
        method: 'POST', credentials: 'same-origin', signal: demande.signal,
        headers: {'Content-Type': 'application/json', 'Accept': 'application/json',
                  'X-CSRFToken': form.querySelector('[name="csrfmiddlewaretoken"]').value},
        body: JSON.stringify({question, event_id: Number(form.dataset.eventId),
                              seance_ids: candidates.map(item => Number(item.dataset.id)), date_debut: debut, date_fin: fin}),
      });
      if (!reponse.ok) {
        afficher(reponse.status === 429 ? 'Trop de recherches en peu de temps. Réessayez dans un instant.'
          : reponse.status === 400 ? 'Recherche refusée : vérifiez la période, ou actualisez la page.'
          : 'La recherche est momentanément indisponible. Réessayez.');
        return;
      }
      const donnees = await reponse.json();
      const retenues = new Set(donnees.seance_ids);
      const visibles = candidates.filter(item => retenues.has(Number(item.dataset.id)));
      visibles.forEach(item => { item.hidden = false; });
      afficher(visibles.length ? `${visibles.length} séance(s) correspondante(s).` : 'Aucun programme correspondant à votre recherche.');
    } catch (exception) {
      if (exception.name !== 'AbortError') afficher('La recherche est momentanément indisponible. Réessayez.');
    } finally {
      if (controleur === demande) { controleur = null; bouton.disabled = desactive; }
    }
  });
})();
