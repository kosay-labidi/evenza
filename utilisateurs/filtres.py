"""Recherche et filtre par rôle de la liste des utilisateurs.

Les paramètres GET passent par ``FiltresForm`` (validation côté serveur) : une valeur invalide est
ignorée, jamais injectée dans la requête. Paramètres : ``q``, ``role``, ``statut``, ``connexion``
(``page`` est géré par la vue).
"""
from django import forms
from django.db.models import Count, Q, Value
from django.db.models.functions import Coalesce, Lower, NullIf

from .models import Utilisateur

PAR_PAGE = 20
STATUTS = [("", "Tous les statuts"), ("actif", "Actifs"), ("inactif", "Désactivés"),
           ("invitation_expiree", "Invitations expirées")]                        # Tâche 25


class FiltresForm(forms.Form):
    q = forms.CharField(required=False, max_length=100)
    role = forms.ChoiceField(required=False, choices=[("", "Tous les rôles"), *Utilisateur.Role.choices])
    statut = forms.ChoiceField(required=False, choices=STATUTS)
    connexion = forms.ChoiceField(required=False, choices=[("", "Toutes"), ("jamais", "Jamais connectés")])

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
    if v.get("statut") in ("actif", "inactif"):
        qs = qs.filter(is_active=v["statut"] == "actif")
    if v.get("connexion") == "jamais":
        qs = qs.filter(last_login__isnull=True)
    if v.get("statut") == "invitation_expiree":                                     # Tâche 25
        from .cycle_vie import invitations_expirees
        qs = qs.filter(pk__in=invitations_expirees().values("pk"))
    return qs


def indicateurs():
    """Les 4 chiffres clés, globaux (sans filtre), en une seule requête d'agrégation."""
    return Utilisateur.objects.aggregate(
        total=Count("pk"),
        actifs=Count("pk", filter=Q(is_active=True)),
        desactives=Count("pk", filter=Q(is_active=False)),
        jamais_connectes=Count("pk", filter=Q(last_login__isnull=True)),
    )


def trier_par_nom(qs):
    """Tri par nom (A → Z), sans tenir compte de la casse. Un compte sans nom est classé à son identifiant."""
    return qs.annotate(nom_tri=Lower(Coalesce(NullIf("last_name", Value("")), "username"))).order_by(
        "nom_tri", Lower("first_name"), "username")
