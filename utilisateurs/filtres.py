"""Recherche et filtre par rôle de la liste des utilisateurs.

Les paramètres GET passent par ``FiltresForm`` (validation côté serveur) : une valeur invalide est
ignorée, jamais injectée dans la requête. Seuls ``q`` et ``role`` existent (``page`` est géré par la vue).
"""
from django import forms
from django.db.models import Q, Value
from django.db.models.functions import Coalesce, Lower, NullIf

from .models import Utilisateur

PAR_PAGE = 20


class FiltresForm(forms.Form):
    q = forms.CharField(required=False, max_length=100)
    role = forms.ChoiceField(required=False, choices=[("", "Tous les rôles"), *Utilisateur.Role.choices])

    def valeurs(self):
        """Filtres valides uniquement (un champ en erreur est ignoré, l'autre s'applique)."""
        self.is_valid()
        return {k: v for k, v in self.cleaned_data.items() if k not in self.errors}


def filtrer(qs, v):
    """Applique les filtres validés (sans tri). ``v`` vient de ``FiltresForm.valeurs()``."""
    q = (v.get("q") or "").strip()
    if q:
        qs = qs.filter(Q(username__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q)
                       | Q(email__icontains=q) | Q(telephone__icontains=q))
    if v.get("role"):
        qs = qs.filter(role=v["role"])
    return qs


def trier_par_nom(qs):
    """Tri par nom (A → Z), sans tenir compte de la casse. Un compte sans nom est classé à son identifiant."""
    return qs.annotate(nom_tri=Lower(Coalesce(NullIf("last_name", Value("")), "username"))).order_by(
        "nom_tri", Lower("first_name"), "username")
