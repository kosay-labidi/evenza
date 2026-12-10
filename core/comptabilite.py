"""Comptabilité (Tâche 16) : lecture seule des montants, exports CSV et PDF par période et par événement.

Accès : ``core.permissions.acces_comptabilite`` (comptable ; l'admin pour la supervision). Lien de menu déclaré
dans ``core.navigation.ESPACE_METIERS``. Aucune vue de ce module n'écrit en base : elles n'acceptent que GET
(un POST reçoit 405).

Montants retenus :
  - billets vendus : inscriptions CONFIRMÉES, datées par leur date d'inscription ;
  - réservations de prestataires : réservations CONFIRMÉES, datées par leur date de demande ;
  - devis acceptés : demandes au statut « Devis accepté » ou « En organisation », datées par leur dernière mise à
    jour (le modèle ne garde pas de date d'acceptation distincte).
Données personnelles : uniquement le nom et l'e-mail (participants, clients).
"""
import csv
from datetime import datetime, time, timedelta
from decimal import Decimal
from io import BytesIO

from django import forms
from django.db.models import Sum
from django.http import HttpResponse
from django.utils import timezone
from django.views.generic import TemplateView

from evenements.models import DemandeEvenement, Evenement
from participants.models import Inscription
from prestataires.models import Reservation

from . import permissions
from .mixins import PermissionRequiseMixin

DEVIS_ACCEPTES = (DemandeEvenement.Statut.ACCEPTEE, DemandeEvenement.Statut.EN_ORGANISATION)


def debut_du_mois(jour=None):
    jour = jour or timezone.localdate()
    return jour.replace(day=1)


def fin_du_mois(jour=None):
    debut = debut_du_mois(jour)
    return (debut.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


class FiltresComptabiliteForm(forms.Form):
    du = forms.DateField(label="Du", required=False, widget=forms.DateInput(attrs={"type": "date"}))
    au = forms.DateField(label="Au", required=False, widget=forms.DateInput(attrs={"type": "date"}))
    evenement = forms.ModelChoiceField(label="Événement", required=False, empty_label="Tous les événements",
                                       queryset=Evenement.objects.order_by("-date_debut"))

    def clean(self):
        donnees = super().clean()
        du, au = donnees.get("du"), donnees.get("au")
        if du and au and au < du:
            raise forms.ValidationError("La date de fin doit être après la date de début.")
        return donnees

    def periode(self):
        """(du, au, evenement) validés ; par défaut, le mois en cours et tous les événements. Des filtres
        invalides sont ignorés (le mois en cours s'affiche, avec le message d'erreur du formulaire)."""
        d = self.cleaned_data if self.is_bound and self.is_valid() else {}
        du = d.get("du") or debut_du_mois()
        au = d.get("au") or fin_du_mois(du)
        return du, au, d.get("evenement")


def _bornes(du, au):
    tz = timezone.get_current_timezone()
    return (timezone.make_aware(datetime.combine(du, time.min), tz),
            timezone.make_aware(datetime.combine(au + timedelta(days=1), time.min), tz))


def releve(du, au, evenement=None):
    """Les trois listes et leurs totaux, en lecture seule (QuerySet ``only`` : nom et e-mail, rien d'autre)."""
    debut, fin = _bornes(du, au)
    billets = (Inscription.objects.filter(statut=Inscription.Statut.CONFIRMEE, date_inscription__gte=debut,
                                          date_inscription__lt=fin)
               .select_related("evenement", "type_billet", "participant")
               .only("date_inscription", "quantite", "montant", "evenement__titre", "type_billet__nom",
                     "participant__first_name", "participant__last_name", "participant__username",
                     "participant__email")
               .order_by("date_inscription"))
    reservations = (Reservation.objects.filter(statut=Reservation.Statut.CONFIRMEE, date_demande__gte=debut,
                                               date_demande__lt=fin)
                    .select_related("evenement", "prestataire", "service")
                    .only("date_demande", "montant", "evenement__titre", "prestataire__nom", "service__nom")
                    .order_by("date_demande"))
    devis = (DemandeEvenement.objects.filter(statut__in=DEVIS_ACCEPTES, date_maj__gte=debut, date_maj__lt=fin)
             .select_related("client", "evenement")
             .only("titre", "date_maj", "montant_devis", "statut", "evenement__titre", "client__first_name",
                   "client__last_name", "client__username", "client__email")
             .order_by("date_maj"))
    if evenement is not None:
        billets = billets.filter(evenement=evenement)
        reservations = reservations.filter(evenement=evenement)
        devis = devis.filter(evenement=evenement)

    def total(qs, champ):
        return qs.aggregate(t=Sum(champ))["t"] or Decimal("0")

    totaux = {"billets": total(billets, "montant"), "reservations": total(reservations, "montant"),
              "devis": total(devis, "montant_devis"),
              "places": billets.aggregate(n=Sum("quantite"))["n"] or 0}
    totaux["recettes"] = totaux["billets"] + totaux["devis"]
    return {"billets": billets, "reservations": reservations, "devis": devis, "totaux": totaux}


def chiffre_du_mois(jour=None):
    """Indicateur de la vue d'ensemble : billets vendus + devis acceptés du mois en cours."""
    r = releve(debut_du_mois(jour), fin_du_mois(jour))
    return r["totaux"]["recettes"]


def nom(compte):
    return compte.get_full_name() or compte.username


def montant(valeur):
    return f"{(valeur or Decimal('0')):.2f}".replace(".", ",")


def lignes(r):
    """Lignes à plat (type, date, événement, libellé, nom, e-mail, montant), communes au CSV et au PDF."""
    for i in r["billets"]:
        yield ("Billet", timezone.localtime(i.date_inscription).strftime("%d/%m/%Y"), i.evenement.titre,
               f"{i.type_billet.nom if i.type_billet else 'Entrée'} x {i.quantite}", nom(i.participant),
               i.participant.email, i.montant)
    for res in r["reservations"]:
        yield ("Réservation prestataire", timezone.localtime(res.date_demande).strftime("%d/%m/%Y"),
               res.evenement.titre, str(res.service), res.prestataire.nom, "", res.montant)
    for d in r["devis"]:
        yield ("Devis accepté", timezone.localtime(d.date_maj).strftime("%d/%m/%Y"),
               d.evenement.titre if d.evenement_id else "", d.titre, nom(d.client), d.client.email, d.montant_devis)


class ComptabiliteMixin(PermissionRequiseMixin):
    """Lecture seule : GET uniquement (un POST, même forcé, n'est jamais traité)."""
    permission = permissions.acces_comptabilite
    http_method_names = ["get", "head", "options"]

    def filtres(self):
        if not hasattr(self, "_filtres"):
            self._filtres = FiltresComptabiliteForm(self.request.GET or None)
        return self._filtres

    def releve(self):
        du, au, evenement = self.filtres().periode()
        return du, au, evenement, releve(du, au, evenement)

    def nom_fichier(self, du, au, extension):
        return f"evenza-comptabilite-{du:%Y%m%d}-{au:%Y%m%d}.{extension}"


class ComptabiliteView(ComptabiliteMixin, TemplateView):
    template_name = "core/comptabilite.html"

    def get_context_data(self, **kwargs):
        du, au, evenement, r = self.releve()
        params = self.request.GET.urlencode()
        return super().get_context_data(form=self.filtres(), du=du, au=au, evenement=evenement, releve=r,
                                        params=params, **kwargs)


class ComptabiliteCsvView(ComptabiliteMixin, TemplateView):
    """Export CSV (utf-8 avec BOM, séparateur « ; », virgule décimale) : ouvert directement par Excel."""
    COLONNES = ("Type", "Date", "Événement", "Libellé", "Nom", "E-mail", "Montant (DT)")

    @staticmethod
    def cellule(valeur):
        """Neutralise les formules (=, +, -, @) qu'un tableur exécuterait à l'ouverture."""
        texte = str(valeur)
        return f"'{texte}" if texte[:1] in ("=", "+", "-", "@", "\t", "\r") else texte

    def get(self, request, *args, **kwargs):
        du, au, _, r = self.releve()
        reponse = HttpResponse(content_type="text/csv; charset=utf-8")
        reponse["Content-Disposition"] = f'attachment; filename="{self.nom_fichier(du, au, "csv")}"'
        reponse.write("﻿")
        ecrivain = csv.writer(reponse, delimiter=";")
        ecrivain.writerow(self.COLONNES)
        for ligne in lignes(r):
            *texte, valeur = ligne
            ecrivain.writerow([self.cellule(v) for v in texte] + [montant(valeur)])
        t = r["totaux"]
        ecrivain.writerow([])
        ecrivain.writerow(["Total billets", "", "", "", "", "", montant(t["billets"])])
        ecrivain.writerow(["Total réservations prestataires", "", "", "", "", "", montant(t["reservations"])])
        ecrivain.writerow(["Total devis acceptés", "", "", "", "", "", montant(t["devis"])])
        return reponse


class ComptabilitePdfView(ComptabiliteMixin, TemplateView):
    """Export PDF (reportlab, déjà installé) : en-tête, période, totaux puis le détail."""

    def get(self, request, *args, **kwargs):
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.lib.units import cm
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

        du, au, evenement, r = self.releve()
        tampon = BytesIO()
        doc = SimpleDocTemplate(tampon, pagesize=landscape(A4), leftMargin=1.5 * cm, rightMargin=1.5 * cm,
                                topMargin=1.5 * cm, bottomMargin=1.5 * cm, title="Évenza · Comptabilité")
        styles = getSampleStyleSheet()
        encre, sable, creme = colors.HexColor("#38302C"), colors.HexColor("#E5D5C3"), colors.HexColor("#F7F2EA")
        styles["Title"].textColor = encre
        elements = [Paragraph("Évenza · Relevé comptable", styles["Title"]),
                    Paragraph(f"Période du {du:%d/%m/%Y} au {au:%d/%m/%Y}"
                              f"{f' · {evenement.titre}' if evenement else ' · tous les événements'}",
                              styles["Normal"]), Spacer(1, 0.5 * cm)]
        t = r["totaux"]
        synthese = Table([["Billets vendus", "Réservations prestataires", "Devis acceptés", "Recettes"],
                          [f"{montant(t['billets'])} DT", f"{montant(t['reservations'])} DT",
                           f"{montant(t['devis'])} DT", f"{montant(t['recettes'])} DT"]])
        synthese.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), encre), ("TEXTCOLOR", (0, 0), (-1, 0), creme),
                                      ("GRID", (0, 0), (-1, -1), 0.5, sable), ("PADDING", (0, 0), (-1, -1), 6)]))
        elements += [synthese, Spacer(1, 0.6 * cm)]
        donnees = [["Type", "Date", "Événement", "Libellé", "Nom", "E-mail", "Montant (DT)"]]
        donnees += [[*(str(v)[:40] for v in ligne[:-1]), montant(ligne[-1])] for ligne in lignes(r)]
        if len(donnees) == 1:
            donnees.append(["Aucune opération sur cette période.", "", "", "", "", "", ""])
        detail = Table(donnees, repeatRows=1)
        detail.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), sable), ("TEXTCOLOR", (0, 0), (-1, -1), encre),
                                    ("FONTSIZE", (0, 0), (-1, -1), 8), ("ALIGN", (-1, 0), (-1, -1), "RIGHT"),
                                    ("LINEBELOW", (0, 0), (-1, -1), 0.25, sable)]))
        elements.append(detail)
        doc.build(elements)
        reponse = HttpResponse(tampon.getvalue(), content_type="application/pdf")
        reponse["Content-Disposition"] = f'attachment; filename="{self.nom_fichier(du, au, "pdf")}"'
        return reponse
