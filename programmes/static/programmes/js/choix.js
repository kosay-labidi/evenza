/* Sélecteur d'événement : afficher dès le choix (le bouton reste pour les navigateurs sans JavaScript). */
document.querySelectorAll('[data-envoi-auto]').forEach(liste => liste.addEventListener('change', () => liste.form.submit()));
