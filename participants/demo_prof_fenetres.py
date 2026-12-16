"""Ouvre deux fenêtres de navigateur INDÉPENDANTES (deux sessions séparées) pour la démonstration :
  - fenêtre gauche  : participant5 (Lina Mansour, Participant, Front-office) ;
  - fenêtre droite  : organisateur (Koussay Organisateur, Back-office).

Prérequis : le serveur tourne sur http://127.0.0.1:8000 (python manage.py runserver) et Playwright est installé.
Lancement (depuis la racine du projet) :   python participants/demo_prof_fenetres.py
Le script reste actif : fermez les fenêtres ou faites Ctrl+C pour terminer. Aucun mot de passe n'est modifié ;
les identifiants sont ceux de démonstration documentés dans le README.
"""
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8000"
MOT_DE_PASSE = "Demo12345!"
FENETRES = [("participant5", "/participants/mes-inscriptions/", 0), ("organisateur", "/participants/", 1)]


def ouvrir(pw, identifiant, chemin, colonne):
    largeur, hauteur = 960, 1000
    navigateur = pw.chromium.launch(headless=False, args=[f"--window-position={colonne * largeur},0",
                                                         f"--window-size={largeur},{hauteur}"])
    contexte = navigateur.new_context(no_viewport=True)
    page = contexte.new_page()
    page.goto(f"{BASE}/comptes/connexion/")
    page.fill("input[name=username]", identifiant)
    page.fill("input[name=password]", MOT_DE_PASSE)
    page.locator("button[type=submit]").last.click()
    page.wait_for_url(lambda u: "connexion" not in u, timeout=15000)
    page.goto(BASE + chemin)
    return navigateur, page


if __name__ == "__main__":
    with sync_playwright() as pw:
        ouverts = [ouvrir(pw, *f) for f in FENETRES]
        print("Deux fenêtres ouvertes. Ctrl+C pour quitter.")
        try:
            while any(n.is_connected() for n, _ in ouverts):
                ouverts[0][1].wait_for_timeout(1000)
        except KeyboardInterrupt:
            pass
