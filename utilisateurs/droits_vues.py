"""Pages des droits fins (Tâche 22) : matrice « Rôles et droits », section « Droits » de la fiche d'un compte,
accorder et retirer un droit individuel.

Aucune règle ici : l'accès passe par ``core.mixins.DroitRequisMixin`` / ``core.permissions.a_droit``, la validation et
l'écriture par ``utilisateurs.droits`` (journalisées).
"""
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.generic import FormView, TemplateView

from core.mixins import DroitRequisMixin
from core.permissions import a_droit

from . import droits
from .forms import AccordDroitForm
from .models import DroitAccorde, JournalAction, Utilisateur

R = Utilisateur.Role
PREFIXE_CASE = "droit__"


# ================================================================== fiche d'un compte : section « Droits »
def contexte_fiche(request, compte):
    """Droits effectifs (avec leur source), formulaire « Accorder un droit » si permis, accords ouverts et historique."""
    acteur = request.user
    gerer = a_droit(acteur, droits.CODE_NON_DELEGABLE, compte) and acteur.pk != compte.pk
    ouverts = list(droits.accords_ouverts(compte))
    proposes = droits.codes_accordables(compte) if gerer and compte.is_active else []
    return {
        "droits_effectifs": droits.droits_effectifs(compte),
        "accords_ouverts": ouverts,
        "accords_termines": list(droits.accords_termines(compte)[:20]),
        "peut_gerer_droits": gerer,
        # Tâche 29 : affichage seulement (état vide « Ce rôle ne peut pas recevoir de droits de gestion »)
        "role_sans_droit": not compte.is_superuser and not any(d.dans_plafond(compte.role) for d in droits.CATALOGUE.values()),
        "form_accord": AccordDroitForm(droits_proposes=proposes) if proposes else None,
    }


class CompteDroitsMixin(DroitRequisMixin):
    """Accorder / retirer : droit « gérer les droits » sur CE compte (hiérarchie peut_gerer_compte)."""
    droit = droits.CODE_NON_DELEGABLE
    droit_sur_objet = True

    def get_cible(self):
        if not hasattr(self, "_compte"):
            self._compte = get_object_or_404(Utilisateur, pk=self.kwargs["pk"])
        return self._compte

    def url_fiche(self):
        return reverse("utilisateurs:utilisateur_detail", args=[self.get_cible().pk]) + "?onglet=acces#droits"   # Tâche 28


class AccorderDroitView(CompteDroitsMixin, FormView):
    """« Accorder un droit » : le formulaire est sur la fiche ; cette page le réaffiche avec ses erreurs (sans
    JavaScript), puis revient à la fiche."""
    form_class = AccordDroitForm
    template_name = "utilisateurs/droit_accorder.html"

    def get_form_kwargs(self):
        compte = self.get_cible()
        proposes = droits.codes_accordables(compte) if compte.is_active else []
        return {**super().get_form_kwargs(), "droits_proposes": proposes}

    def get_context_data(self, **kwargs):
        compte = self.get_cible()
        return super().get_context_data(compte=compte, refus=self.refus_general(), **kwargs)

    def refus_general(self):
        compte = self.get_cible()
        if compte.pk == self.request.user.pk:
            return "Vous ne pouvez pas vous accorder un droit à vous-même."
        if not compte.is_active:
            return "Ce compte est désactivé : réactivez-le avant de lui accorder un droit."
        if not droits.codes_accordables(compte):
            return "Aucun droit ne peut être accordé à ce compte : il a déjà tous ceux que son rôle peut recevoir."
        return None

    def form_valid(self, form):
        compte = self.get_cible()
        code = form.cleaned_data["code"]
        crees, refus = droits.accorder(self.request.user, compte, code, form.cleaned_data["motif"].strip(),
                                       form.cleaned_data["fin"], request=self.request)
        if refus:
            form.add_error(None, refus)
            return self.form_invalid(form)
        noms = ", ".join(f"« {droits.droit(a.code).libelle} »" for a in crees)
        messages.success(self.request, f"{noms} accordé{'s' if len(crees) > 1 else ''} à {compte}. "
                                       "Le titulaire est prévenu par e-mail.")
        return redirect(self.url_fiche())


class RetirerDroitView(CompteDroitsMixin, TemplateView):
    """GET : confirmation. POST : retrait (``revoque_le`` / ``revoque_par`` ; la ligne est conservée)."""
    template_name = "utilisateurs/droit_retirer.html"

    def get_accord(self):
        return get_object_or_404(DroitAccorde, pk=self.kwargs["accord"], utilisateur=self.get_cible())

    def get_context_data(self, **kwargs):
        accord = self.get_accord()
        kwargs.pop("accord", None)                       # paramètre d'URL (identifiant) remplacé par l'objet
        return super().get_context_data(compte=self.get_cible(), accord=accord, droit=droits.droit(accord.code),
                                        refus=droits.motif_refus_retrait(self.request.user, accord), **kwargs)

    def post(self, request, *args, **kwargs):
        accord = self.get_accord()
        refus = droits.retirer(request.user, accord, request=request)
        if refus:
            messages.error(request, refus)
        else:
            messages.success(request, f"« {droits.droit(accord.code).libelle} » est retiré à {accord.utilisateur}. "
                                      "Le titulaire est prévenu par e-mail.")
        return redirect(self.url_fiche())


# ================================================================== matrice « Rôles et droits »
def nom_case(role, code):
    return f"{PREFIXE_CASE}{role}__{code}"


def cases_cochees(post):
    """Cellules (role, code) cochées dans un POST (toute case envoyée, même hors règles : la validation tranche)."""
    cochees = set()
    for cle in post:
        if cle.startswith(PREFIXE_CASE) and post.get(cle):
            role, _, code = cle[len(PREFIXE_CASE):].partition("__")
            cochees.add((role, code))
    return cochees


def lignes_matrice(valeurs, actuelles=None):
    """Structure du tableau : [(module, [ {droit, cellules: [...]} ])]. Rien n'est décidé dans le gabarit."""
    defaut = droits.matrice_effective({})
    actuelles = valeurs if actuelles is None else actuelles
    groupes = []
    for module, liste in droits.modules_du_catalogue():
        lignes = []
        for d in liste:
            cellules = []
            for role, libelle in R.choices:
                cellule = {"role": role, "libelle_role": libelle, "nom": nom_case(role, d.code),
                           "id": f"c-{role.lower()}-{d.code.replace('.', '-')}"}
                if role not in d.plafond:
                    cellule["etat"] = "hors_plafond"
                else:
                    cellule.update(etat="verrouille" if role in d.verrouille else "libre",
                                   coche=valeurs[(role, d.code)],
                                   modifie=actuelles[(role, d.code)] != defaut[(role, d.code)],
                                   requiert=" ".join(nom_case(role, dep) for dep in d.requiert))
                cellules.append(cellule)
            lignes.append({"droit": d, "cellules": cellules})
        groupes.append((module, lignes))
    return groupes


def resume_changements(changes):
    """Changements regroupés par rôle pour l'étape de confirmation, avec le nombre de comptes actifs concernés."""
    actifs = droits.comptes_actifs_par_role({c["role"] for c in changes})
    par_role = {}
    for c in changes:
        bloc = par_role.setdefault(c["role"], {"role": c["role"], "libelle": R(c["role"]).label,
                                               "comptes": actifs.get(c["role"], 0), "accordes": [], "retires": [],
                                               "sensible": False})
        bloc["accordes" if c["accorde"] else "retires"].append(c["droit"])
        bloc["sensible"] = bloc["sensible"] or (c["accorde"] and c["droit"].sensible)
    return list(par_role.values())


class RolesDroitsView(DroitRequisMixin, TemplateView):
    """GET : la matrice. POST ``etape=verifier`` : étape de confirmation rendue par le serveur (rien n'est enregistré).
    POST ``etape=confirmer`` : tout est revalidé, puis enregistré (une entrée de journal)."""
    template_name = "utilisateurs/roles_droits.html"
    droit = droits.CODE_NON_DELEGABLE

    def get_context_data(self, **kwargs):
        valeurs = kwargs.pop("valeurs", None)
        actuelles = droits.matrice_effective()
        dernieres = JournalAction.objects.filter(action__in=[JournalAction.Action.DROITS_ROLE_MODIFIES,
                                                             JournalAction.Action.DROITS_REINITIALISES])[:5]
        from .journal import preparer
        from .roles import TEXTES
        # Tâche 28 : description de chaque rôle (cible des liens « Description complète du rôle → » de la fiche)
        descriptions = [{"code": code, "libelle": libelle, **TEXTES[code]} for code, libelle in R.choices]
        return super().get_context_data(descriptions_roles=descriptions,
            groupes=lignes_matrice(valeurs if valeurs is not None else actuelles, actuelles),
            roles=R.choices, empreinte=droits.empreinte_matrice(),
            nb_personnalisees=droits.DroitRole.objects.count(), dernieres=preparer(list(dernieres)), **kwargs)

    def post(self, request, *args, **kwargs):
        valeurs, erreurs, ajouts = droits.normaliser_matrice(cases_cochees(request.POST))
        if erreurs:
            for e in erreurs:
                messages.error(request, e)
            messages.error(request, "Rien n'a été enregistré : corrigez la matrice puis enregistrez de nouveau.")
            return self.render_to_response(self.get_context_data(), status=400)
        changes = droits.changements_matrice(valeurs)
        if not changes:
            messages.info(request, "Aucun changement : la matrice est déjà dans cet état.")
            return redirect("utilisateurs:roles_droits")
        etape = request.POST.get("etape")
        if etape != "confirmer" or request.POST.get("empreinte") != droits.empreinte_matrice():
            if etape == "confirmer":
                messages.warning(request, "La matrice a changé entre-temps : vérifiez de nouveau les changements.")
            cochees = [nom_case(r, c) for (r, c), v in valeurs.items() if v]
            return self.render_to_response(self.get_context_data(
                valeurs=valeurs, confirmation={"roles": resume_changements(changes), "cochees": cochees,
                                               "ajouts": [{"role": R(r).label, "droit": droits.droit(dep),
                                                           "par": droits.droit(par)} for r, dep, par in ajouts]}))
        changes = droits.enregistrer_matrice(request.user, valeurs)
        messages.success(request, f"Matrice enregistrée : {len(changes)} changement{'s' if len(changes) > 1 else ''}. "
                                  "Les comptes concernés ont leurs nouveaux accès dès leur prochaine page.")
        return redirect("utilisateurs:roles_droits")


class RolesDroitsReinitialiserView(DroitRequisMixin, TemplateView):
    """« Rétablir les valeurs par défaut » : confirmation (GET), puis suppression de toutes les lignes (POST)."""
    template_name = "utilisateurs/roles_droits_reinitialiser.html"
    droit = droits.CODE_NON_DELEGABLE

    def get_context_data(self, **kwargs):
        lignes = list(droits.DroitRole.objects.all())
        changes = [{"role": l.role, "code": l.code, "droit": droits.droit(l.code), "accorde": not l.accorde}
                   for l in lignes if l.code in droits.CATALOGUE]
        return super().get_context_data(roles_touches=resume_changements(changes), nb=len(lignes), **kwargs)

    def post(self, request, *args, **kwargs):
        nombre = droits.reinitialiser_matrice(request.user)
        if nombre:
            messages.success(request, "Valeurs par défaut rétablies : chaque rôle a de nouveau les accès d'origine.")
        else:
            messages.info(request, "La matrice était déjà aux valeurs par défaut.")
        return redirect("utilisateurs:roles_droits")
