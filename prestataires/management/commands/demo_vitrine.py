"""python manage.py demo_vitrine : complète les prestataires existants pour la vitrine 3D.

Pour chaque prestataire, seuls les champs VIDES sont remplis (ville, spécialité, objet signature), et seulement
les services sans formule reçoivent 3 formules de démonstration. Un prestataire déjà rempli n'est pas modifié.
Aucune fiche n'est créée ni supprimée. La commande peut être relancée sans risque.
"""
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from prestataires.models import Formule, Prestataire, PrestataireService

PP, FF, AG = Formule.Unite.PAR_PERSONNE, Formule.Unite.FORFAIT, Formule.Unite.PAR_AGENT

# (ville, objet, spécialité, unité, [(formule, détail, prix), ×3]) : profils inspirés de la maquette
PROFILS = {
    "TRAITEUR": [
        ("Tunis", "piece", "La pièce montée signature, trois étages de crème vanille et de fleurs fraîches.", PP,
         [("Classique", "Entrée · plat · dessert", 19), ("Signature", "+ cocktail dînatoire", 27),
          ("Prestige", "+ pièce montée & champagne", 38)]),
        ("Sousse", "couscous", "Le couscous au poisson du Sahel, servi dans de grands plats en terre cuite.", PP,
         [("Tradition", "Couscous · fruits", 15), ("Fête", "+ briks & méchouia", 21),
          ("Grand Sahel", "+ pâtisseries", 28)]),
        ("Tunis", "buffet", "Le grand buffet de fruits et de mezzés, coloré et généreux.", PP,
         [("Mezzés", "Froids et chauds", 14), ("Buffet", "+ grillades", 22), ("Ifriqiya", "+ méchoui", 31)]),
        ("Tunis", "cloche", "La cuisine sous cloche : des assiettes dressées comme dans un restaurant étoilé.", PP,
         [("Dîner", "4 temps", 28), ("Gala", "6 temps + accords", 42), ("Étoile", "8 temps + chef", 59)]),
        ("La Marsa", "macarons", "La tour de macarons aux couleurs de ton événement, jusqu'à 400 pièces.", PP,
         [("Tour", "100 macarons", 6), ("Candy bar", "+ mignardises", 11), ("Dorée", "+ dragées & boîtes", 16)]),
        ("Hammamet", "patisserie", "Baklawa, kaak warka et makroudh : un plateau de pâtisseries tunisiennes maison.",
         PP, [("Plateau", "Pâtisseries · thé", 9), ("Douceurs", "+ bar à jus", 14),
              ("Jasmin", "+ fontaine chocolat", 19)]),
    ],
    "SON": [
        ("Hammamet", "platine", "Oriental, house et années 80 : la piste ne reste jamais vide.", FF,
         [("Soirée", "DJ 4 h", 875), ("Nuit", "DJ 6 h + lumières", 1250), ("Festival", "DJ 8 h + fumée", 1700)]),
        ("Tunis", "darbouka", "Musique andalouse et malouf pour une entrée des mariés inoubliable.", FF,
         [("Zaffa", "Entrée des mariés", 900), ("Soirée", "+ 2 h de concert", 1800), ("Royal", "+ chanteuse", 2600)]),
        ("Sfax", "micro", "Le micro vintage pour les discours, les toasts et le karaoké.", FF,
         [("Discours", "2 micros HF", 350), ("Karaoké", "+ écran & playlist", 700), ("Show", "+ animateur", 1100)]),
        ("Sousse", "enceinte", "Des enceintes puissantes pour les grandes salles et les jardins.", FF,
         [("Salle", "2 enceintes", 620), ("Jardin", "4 enceintes + sub", 950), ("Concert", "Ligne complète", 1600)]),
        ("Tunis", "batterie", "Un vrai groupe live : jazz, soul et reprises pour danser.", FF,
         [("Trio", "Jazz 2 h", 1500), ("Quintet", "Soul 3 h", 2400), ("Big band", "8 musiciens", 3900)]),
    ],
    "LUMIERE": [
        ("Tunis", "bougies", "Des centaines de bougies pour une lumière chaude et douce.", FF,
         [("Table", "200 bougies LED", 450), ("Salle", "500 bougies", 950),
          ("Féerie", "1 000 bougies + photophores", 1600)]),
        ("La Marsa", "lanterne", "Lanternes en laiton ciselé, inspirées des médinas.", FF,
         [("Allée", "10 lanternes", 500), ("Patio", "30 lanternes", 1100),
          ("Médina", "60 lanternes + guirlandes", 1900)]),
        ("Sousse", "lustre", "Le lustre de cristal suspendu au-dessus de la table d'honneur.", FF,
         [("Lustre", "1 lustre cristal", 813), ("Salon", "3 lustres", 1700), ("Palais", "Plafond lumineux", 3200)]),
        ("Hammamet", "projecteur", "Projecteurs et jeux de lumière pour la piste de danse.", FF,
         [("Piste", "4 projecteurs", 625), ("Show", "+ lyres motorisées", 1200), ("Club", "+ laser & fumée", 1800)]),
    ],
    "DECOR": [
        ("Sfax", "bouquet", "Des bouquets de roses et de pivoines, composés le matin même.", FF,
         [("Tables", "10 centres de table", 900), ("Salle", "+ bouquet de mariée", 1875),
          ("Jardin", "+ guirlandes de fleurs", 2800)]),
        ("Hammamet", "arche", "L'arche de fleurs blanches pour la cérémonie et les photos.", FF,
         [("Arche", "Arche fleurie", 1650), ("Cérémonie", "+ allée de pétales", 2300),
          ("Conte", "+ voilages & lumières", 3100)]),
        ("Tunis", "miroir", "Miroirs dorés, chandeliers et vaisselle ancienne pour un décor de palais.", FF,
         [("Accueil", "Miroir de plan de table", 700), ("Palais", "Décor complet", 2250),
          ("Royal", "+ trône des mariés", 3600)]),
        ("Tunis", "suspension", "Des boules de verdure suspendues au-dessus des tables.", FF,
         [("Nuage", "6 suspensions", 1100), ("Jardin", "15 suspensions", 2100), ("Forêt", "Plafond végétal", 3500)]),
        ("Sousse", "vase", "Vases en céramique et linge naturel pour un décor simple et élégant.", FF,
         [("Simple", "Vases & nappes lin", 600), ("Élégant", "+ fleurs séchées", 1400),
          ("Complet", "+ signalétique", 2000)]),
    ],
    "PHOTO": [
        ("Tunis", "appareil", "Photo et vidéo, lumière naturelle et moments volés.", FF,
         [("Reportage", "Photo 6 h", 1125), ("Film", "+ vidéo souvenir", 1900),
          ("Cinéma", "+ drone & album luxe", 2800)]),
        ("La Marsa", "camera", "Un vrai film de votre journée, tourné comme au cinéma.", FF,
         [("Teaser", "Clip 3 min", 1500), ("Film", "Film 20 min", 2600), ("Long", "+ making-of", 3800)]),
        ("Sfax", "polaroid", "Le photobooth instantané : les invités repartent avec leur photo.", FF,
         [("Booth", "3 h de photobooth", 900), ("Fête", "+ accessoires", 1200),
          ("Livre d'or", "+ album des invités", 1600)]),
        ("Sousse", "objectif", "Portraits et photos de groupe, retouche incluse.", FF,
         [("Portraits", "Photo 3 h", 813), ("Journée", "Photo 8 h", 1400), ("Duo", "2 photographes", 2100)]),
    ],
    "SECURITE": [
        ("Tunis", "bouclier", "Des agents discrets en costume, formés aux événements.", AG,
         [("Accueil", "Agent d'accueil", 90), ("Sécurité", "Agent certifié", 120), ("VIP", "Garde du corps", 220)]),
        ("Sousse", "barriere", "Contrôle des billets à l'entrée et gestion des files.", AG,
         [("Entrée", "Contrôleur billets", 70), ("Scan", "+ scanner QR", 95),
          ("Complet", "+ barrières & potelets", 130)]),
        ("Tunis", "talkie", "Une équipe reliée par radio pour coordonner toute la soirée.", AG,
         [("Équipe", "Agent radio", 85), ("Coordination", "+ chef d'équipe", 140),
          ("PC sécurité", "+ poste central", 190)]),
        ("La Marsa", "cle", "Voituriers en gants blancs pour accueillir tes invités.", AG,
         [("Voiturier", "1 voiturier", 80), ("Parking", "+ placier", 120), ("Prestige", "+ navette", 210)]),
    ],
}


def profil(type_service, pk):
    profils = PROFILS.get(type_service) or PROFILS["TRAITEUR"]
    return profils[pk % len(profils)]


class Command(BaseCommand):
    help = "Remplit ville, spécialité, objet signature et 3 formules des prestataires qui n'en ont pas."

    @transaction.atomic
    def handle(self, *args, **options):
        nb_fiches = nb_formules = 0
        for p in Prestataire.objects.prefetch_related("services").order_by("pk"):
            svc = p.service_principal
            ville, objet, spec, _, _ = profil(svc.type if svc else "TRAITEUR", p.pk)
            champs = []
            if not p.ville.strip():
                p.ville = ville
                champs.append("ville")
            if not p.specialite.strip():
                p.specialite = spec
                champs.append("specialite")
            if not p.objet_signature:
                p.objet_signature = objet
                champs.append("objet_signature")
            if champs:
                p.save(update_fields=champs)
                nb_fiches += 1
            for offre in PrestataireService.objects.filter(prestataire=p).select_related("service"):
                if Formule.objects.filter(prestataire=p, service=offre.service).exists():
                    continue
                *_, unite, formules = profil(offre.service.type, p.pk)
                for ordre, (nom, detail, prix) in enumerate(formules):
                    f = Formule(prestataire=p, service=offre.service, nom=nom, description=detail,
                                prix=Decimal(prix), unite=unite, ordre=ordre)
                    f.full_clean()
                    f.save()
                    nb_formules += 1
        self.stdout.write(self.style.SUCCESS(
            f"Vitrine : {nb_fiches} fiche(s) complétée(s), {nb_formules} formule(s) créée(s)."))
