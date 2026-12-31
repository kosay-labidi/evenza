"""Tâche 24 : page « Statistiques » de la gestion des utilisateurs (droit « utilisateurs.statistiques »)."""
from django.urls import reverse
from django.views.generic import TemplateView

from core.mixins import DroitRequisMixin
from core.permissions import a_droit

from . import cycle_vie
from . import statistiques as st


class StatistiquesView(DroitRequisMixin, TemplateView):
    droit = "utilisateurs.statistiques"
    template_name = "utilisateurs/statistiques.html"

    def get_context_data(self, **kwargs):
        p = st.periode_depuis_get(self.request.GET)
        chiffres = st.chiffres_cles(p)
        secu = st.securite(p)
        insc = st.inscriptions(p)
        cnx = st.connexions(p)
        # Les tuiles mènent à la liste pré-filtrée seulement si l'on peut la consulter.
        liste = reverse("utilisateurs:utilisateur_liste") if a_droit(self.request.user, "utilisateurs.voir") else None
        lien = (lambda q: f"{liste}{q}") if liste else (lambda q: None)
        tuiles = [
            {"titre": "Comptes", "valeur": chiffres["total"], "lien": lien(""),
             "variation": st.variation(chiffres["total"], chiffres["total_debut"]),
             "aide": f"{chiffres['actifs']} actifs · {chiffres['desactives']} désactivés"},
            {"titre": "Nouveaux comptes", "valeur": chiffres["crees"], "lien": None,
             "variation": st.variation(chiffres["crees"], chiffres["crees_prec"])},
            {"titre": "Connexions", "valeur": chiffres["connexions"], "lien": None,
             "variation": st.variation(chiffres["connexions"], chiffres["connexions_prec"]),
             "aide": f"{chiffres['connectes']} compte{'s' if chiffres['connectes'] > 1 else ''} connecté{'s' if chiffres['connectes'] > 1 else ''}"},
            {"titre": "Connexions bloquées", "valeur": secu["bloquees"], "lien": None,
             "variation": st.variation(secu["bloquees"], secu["bloquees_prec"]), "inverse": True},
            {"titre": "Jamais connectés", "valeur": chiffres["jamais_connectes"], "lien": lien("?connexion=jamais"),
             "aide": "état actuel"},
            {"titre": "Désactivés", "valeur": chiffres["desactives"], "lien": lien("?statut=inactif"),
             "aide": "état actuel"},
        ]
        return super().get_context_data(
            periode=p, periodes=st.PERIODES, tuiles=tuiles, chiffres=chiffres, securite=secu,
            activite=st.activite(), jours_inactivite=st.JOURS_INACTIVITE,
            g_inscriptions=st.courbe(insc, p), g_connexions=st.barres(cnx, p),
            g_roles=st.barres_horizontales(st.repartition_roles()),
            g_methodes=st.barres_horizontales(st.connexions_par_methode(p)),
            base_presque_vide=chiffres["total"] <= 1,
            # Tâche 25 : encart « Cycle de vie » (droit « utilisateurs.voir », comme la liste)
            cycle_vie=cycle_vie.resume() if liste else None, url_liste=liste, **kwargs)
