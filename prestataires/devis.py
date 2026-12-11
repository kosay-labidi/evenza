"""Devis PDF d'une réservation (« Mon événement » → tiroir → Récapitulatif). reportlab est déjà installé."""
from io import BytesIO

from django.http import HttpResponse
from django.utils import timezone
from django.utils.text import slugify
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

ENCRE, OR, BRONZE, FILET, FOND = (HexColor(c) for c in ("#38302C", "#C5A880", "#A58A68", "#E5D5C3", "#FBF8F3"))


def devis_pdf(reservation, fiche):
    # Helvetica / Times (Latin-1) n'ont pas l'espace fine insécable des montants : espace simple
    fiche = {k: v.replace("\u202f", " ") if isinstance(v, str) else v for k, v in fiche.items()}
    tampon = BytesIO()
    c = canvas.Canvas(tampon, pagesize=A4)
    larg, haut = A4
    c.setTitle(f"Devis · {fiche['nom']} · {fiche['evenement']}")
    c.setFillColor(FOND)
    c.rect(0, 0, larg, haut, stroke=0, fill=1)
    c.setStrokeColor(OR)
    c.setLineWidth(0.8)
    c.rect(28, 28, larg - 56, haut - 56, stroke=1, fill=0)

    y = haut - 90
    c.setFillColor(BRONZE)
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(60, y, "ÉVENZA · DEVIS INDICATIF")
    c.drawRightString(larg - 60, y, f"N° EVZ-{reservation.pk:05d}")
    y -= 40
    c.setFillColor(ENCRE)
    c.setFont("Times-Italic", 28)
    c.drawString(60, y, fiche["nom"])
    y -= 22
    c.setFont("Helvetica", 10.5)
    c.setFillColor(BRONZE)
    c.drawString(60, y, f"{fiche['type']} · {fiche['service']}")

    y -= 46
    lignes = [("Événement", fiche["evenement"]), ("Date · créneau", f"{fiche['date']} · {fiche['creneau']}"),
              ("Prestation", fiche["service"]), ("Prix unitaire", f"{fiche['unitaire']} DT"),
              ("Quantité", fiche["quantite"]), ("Statut", fiche["statut"])]
    for libelle, valeur in lignes:
        c.setFillColor(BRONZE)
        c.setFont("Helvetica-Bold", 8)
        c.drawString(60, y, libelle.upper())
        c.setFillColor(ENCRE)
        c.setFont("Helvetica", 11)
        c.drawString(200, y, str(valeur)[:70])
        y -= 10
        c.setStrokeColor(FILET)
        c.setDash(2, 3)
        c.line(60, y, larg - 60, y)
        c.setDash()
        y -= 20

    y -= 12
    c.setFillColor(ENCRE)
    c.setFont("Helvetica-Bold", 9)
    c.drawString(60, y, "TOTAL")
    c.setFont("Times-Italic", 26)
    c.drawRightString(larg - 60, y - 4, f"{fiche['total']} DT")

    c.setFont("Helvetica", 8.5)
    c.setFillColor(BRONZE)
    c.drawString(60, 60, f"Établi le {timezone.localtime():%d/%m/%Y à %H:%M} · montant indicatif, "
                         "à confirmer par le prestataire.")
    c.showPage()
    c.save()
    reponse = HttpResponse(tampon.getvalue(), content_type="application/pdf")
    nom = slugify(f"devis-{fiche['nom']}-{fiche['evenement']}") or "devis"
    reponse["Content-Disposition"] = f'attachment; filename="{nom}.pdf"'
    return reponse
