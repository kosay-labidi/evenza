"""python manage.py seed_demo : remplit la base avec des données de démonstration."""
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from evenements.models import Categorie, DemandeEvenement, Evenement, Lieu
from participants.models import Inscription, TypeBillet
from prestataires.models import Prestataire, Reservation, Service
from programmes.models import Seance
from ressources.models import Affectation, Ressource
from utilisateurs.models import Utilisateur

MDP = "Demo12345!"


class Command(BaseCommand):
    help = "Crée des utilisateurs, événements, programmes, prestataires, inscriptions et ressources de démonstration."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Vide les données Évenza avant de recréer.")

    @transaction.atomic
    def handle(self, *args, **opts):
        if opts["reset"]:
            for m in (DemandeEvenement, Affectation, Reservation, Inscription, TypeBillet, Seance, Evenement, Ressource,
                      Prestataire, Service, Lieu, Categorie):
                m.objects.all().delete()
            Utilisateur.objects.exclude(is_superuser=True).delete()

        # --- utilisateurs ---
        admin, created = Utilisateur.objects.get_or_create(username="admin", defaults={
            "email": "admin@evenza.tn", "role": "ADMIN", "is_staff": True, "is_superuser": True, "first_name": "Admin"})
        if created:
            admin.set_password("Admin12345!"); admin.save()
        def user(username, role, prenom, nom):
            u, c = Utilisateur.objects.get_or_create(username=username, defaults={
                "role": role, "first_name": prenom, "last_name": nom, "email": f"{username}@evenza.tn"})
            if c:
                u.set_password(MDP); u.save()
            return u
        org = user("organisateur", "ORGANISATEUR", "Koussay", "Organisateur")
        parts = [user("participant", "PARTICIPANT", "Sara", "Ben Ali")] + [
            user(f"participant{i}", "PARTICIPANT", p, n) for i, (p, n) in enumerate(
                [("Yassine", "Trabelsi"), ("Amira", "Gharbi"), ("Omar", "Jaziri"), ("Lina", "Mansour")], start=2)]
        presta = user("prestataire", "PRESTATAIRE", "Nour", "Traiteur")
        client = user("client", "CLIENT", "Mehdi", "Ben Salah")
        # Tâche 16 : un compte par métier de l'agence (même mot de passe que les autres comptes de démo)
        agent = user("accueil", "AGENT_ACCUEIL", "Rania", "Accueil")
        user("logistique", "LOGISTIQUE", "Walid", "Logistique")
        user("commercial", "COMMERCIAL", "Ines", "Clientèle")
        user("comptable", "COMPTABLE", "Hichem", "Comptable")

        # --- référentiels ---
        cats = {n: Categorie.objects.get_or_create(nom=n)[0] for n in ["Concert", "Mariage", "Conférence", "Gala", "Festival"]}
        lieux = {
            "carthage": Lieu.objects.get_or_create(nom="Théâtre de Carthage", defaults={"adresse": "Carthage", "ville": "Tunis", "capacite": 7500})[0],
            "sbs": Lieu.objects.get_or_create(nom="Dar Sidi Bou Saïd", defaults={"adresse": "Rue Habib Thameur", "ville": "Sidi Bou Saïd", "capacite": 250})[0],
            "sousse": Lieu.objects.get_or_create(nom="Palais des congrès", defaults={"adresse": "Bd du 14 janvier", "ville": "Sousse", "capacite": 900})[0],
            "esprit": Lieu.objects.get_or_create(nom="ESPRIT – Amphi A", defaults={"adresse": "El Ghazala", "ville": "Ariana", "capacite": 300})[0],
        }

        now = timezone.now().replace(minute=0, second=0, microsecond=0)
        def evt(titre, cat, lieu, jours, heure, duree, cap, prix, statut="PUBLIE", desc=""):
            d = (now + timedelta(days=jours)).replace(hour=heure)
            e, _ = Evenement.objects.get_or_create(titre=titre, defaults=dict(
                categorie=cats[cat], lieu=lieux[lieu], organisateur=org, date_debut=d, date_fin=d + timedelta(hours=duree),
                capacite=cap, prix=prix, statut=statut, description=desc))
            return e
        festival = evt("Tunis Summer Festival", "Concert", "carthage", 20, 21, 4, 5000, 45,
                       desc="Trois artistes, une scène, une nuit d'été à Carthage.")
        mariage = evt("Mariage Ines & Karim", "Mariage", "sbs", 35, 19, 6, 120, 0,
                      desc="Cérémonie, dîner et soirée dansante.")
        conf = evt("Forum IA & Logiciel", "Conférence", "sousse", 12, 9, 8, 600, 20,
                   desc="Journée de conférences sur l'IA et le génie logiciel.")
        evt("Gala de fin d'année ESPRIT", "Gala", "esprit", 50, 20, 4, 3, 30,
            desc="Dîner de gala (3 places pour tester la liste d'attente).")
        evt("Festival Jazz de Tabarka", "Festival", "carthage", 60, 18, 6, 4000, 35,
            desc="Trois jours de jazz face à la mer.")
        evt("Festival de Hammamet (brouillon)", "Festival", "carthage", 70, 18, 6, 3000, 35, statut="BROUILLON")

        # --- types de billets ---
        for e in Evenement.objects.all():
            if e.types_billet.exists():
                continue
            if e.prix:
                TypeBillet.objects.create(evenement=e, nom="Standard", prix=e.prix, description="Accès à l'événement")
                TypeBillet.objects.create(evenement=e, nom="VIP", prix=round(e.prix * 25) / 10, quota=max(1, e.capacite // 10),
                                          description="Placement privilégié et accueil dédié")
                TypeBillet.objects.create(evenement=e, nom="Étudiant", prix=round(e.prix * 6) / 10,
                                          description="Sur présentation de la carte étudiante")
            else:
                TypeBillet.objects.create(evenement=e, nom="Invité", prix=0, description="Sur invitation")

        # --- programme ---
        if not conf.seances.exists():
            s = conf.date_debut
            for t, h in [("Ouverture", 1), ("L'IA générative en entreprise", 2),
                         ("Architecture MVT et microservices", 2), ("Table ronde", 2)]:
                Seance.objects.create(evenement=conf, titre=t, description="Séance du programme", date=s)
                s += timedelta(hours=h)
        if not festival.seances.exists():
            s = festival.date_debut
            for t in ["Ouverture des portes", "Première partie", "Le show"]:
                Seance.objects.create(evenement=festival, titre=t, description="Séance du festival", date=s)
                s += timedelta(hours=1)

        # --- prestataires ---
        svc = {t: Service.objects.get_or_create(nom=n, type=t)[0] for t, n in
               [("TRAITEUR", "Dîner complet"), ("SON", "Sonorisation"), ("LUMIERE", "Éclairage scène"), ("PHOTO", "Reportage photo")]}
        p1 = Prestataire.objects.get_or_create(nom="Délices de Carthage", defaults={"telephone": "71 000 001", "email": "contact@delices.tn"})[0]
        p1.services.add(svc["TRAITEUR"])
        p2 = Prestataire.objects.get_or_create(nom="Sound & Light Tunis", defaults={"telephone": "71 000 002"})[0]
        p2.services.add(svc["SON"], svc["LUMIERE"])
        p3 = Prestataire.objects.get_or_create(nom="Studio Lumière", defaults={"telephone": "71 000 003"})[0]
        p3.services.add(svc["PHOTO"])
        Reservation.objects.get_or_create(evenement=festival, prestataire=p2, service=svc["SON"], defaults={"montant": 8000, "statut": "CONFIRMEE"})
        Reservation.objects.get_or_create(evenement=mariage, prestataire=p1, service=svc["TRAITEUR"], defaults={"montant": 12000})
        Reservation.objects.get_or_create(evenement=mariage, prestataire=p3, service=svc["PHOTO"], defaults={"montant": 2500})
        # compte « prestataire » rattaché à la fiche « Délices de Carthage » : une réservation demandée
        # (mariage, ci-dessus) et une confirmée (forum)
        if p1.compte_id is None and not Prestataire.objects.filter(compte=presta).exists():
            p1.compte = presta
            p1.save(update_fields=["compte"])
        Reservation.objects.get_or_create(evenement=conf, prestataire=p1, service=svc["TRAITEUR"],
                                          defaults={"montant": 4500, "statut": "CONFIRMEE"})

        # --- ressources ---
        r1 = Ressource.objects.get_or_create(nom="Écran LED 6×3 m", defaults={"type": "MATERIEL", "quantite": 2})[0]
        r2 = Ressource.objects.get_or_create(nom="Projecteur lyre", defaults={"type": "MATERIEL", "quantite": 24})[0]
        Ressource.objects.get_or_create(nom="Minibus 20 places", defaults={"type": "VEHICULE", "quantite": 3})
        Affectation.objects.get_or_create(ressource=r1, evenement=festival, defaults={"debut": festival.date_debut, "fin": festival.date_fin, "quantite": 1})
        Affectation.objects.get_or_create(ressource=r2, evenement=festival, defaults={"debut": festival.date_debut, "fin": festival.date_fin, "quantite": 16})

        # --- inscriptions ---
        for p in parts[:4]:
            if not festival.inscriptions.filter(participant=p).exists():
                Inscription.inscrire(festival, p, festival.types_billet.first(), 2)
        for p in parts[:2]:
            if not conf.inscriptions.filter(participant=p).exists():
                Inscription.inscrire(conf, p)

        self._demandes(client, org, cats, lieux, now)

        # --- Tâche 16 : l'agent d'accueil est affecté au festival et au forum ---
        festival.agents_accueil.add(agent)
        conf.agents_accueil.add(agent)

        self.stdout.write(self.style.SUCCESS("Données de démonstration créées."))
        self.stdout.write("  admin        / Admin12345!   (superutilisateur, /admin/)")
        self.stdout.write(f"  organisateur / {MDP}")
        self.stdout.write(f"  participant  / {MDP}")
        self.stdout.write(f"  client       / {MDP}   (une demande d'organisation de chaque statut)")
        self.stdout.write(f"  prestataire  / {MDP}   (fiche « Délices de Carthage »)")
        self.stdout.write(f"  accueil      / {MDP}   (agent d'accueil : festival et forum)")
        self.stdout.write(f"  logistique   / {MDP}   (responsable logistique)")
        self.stdout.write(f"  commercial   / {MDP}   (chargé de clientèle)")
        self.stdout.write(f"  comptable    / {MDP}   (comptable, lecture seule)")

    @staticmethod
    def _demandes(client, org, cats, lieux, now):
        """Une demande d'organisation par statut pour le compte « client », obtenue avec les méthodes métier
        (mêmes transitions que dans l'application). Rejouable : une demande déjà présente est laissée telle quelle."""
        S = DemandeEvenement.Statut
        jour = timezone.localdate()

        def demande(titre, cat, jours, invites, budget, statut):
            d, cree = DemandeEvenement.objects.get_or_create(client=client, titre=titre, defaults=dict(
                type_evenement=cats[cat], description=f"{titre} : demande de démonstration.", ville="Tunis",
                date_souhaitee=jour + timedelta(days=jours), nb_invites=invites, budget_indicatif=Decimal(budget)))
            if not cree:
                return d
            if statut == S.ANNULEE:
                d.annuler()
                return d
            if statut == S.REFUSEE:
                d.refuser("La date demandée est déjà réservée pour un autre événement.")
                return d
            if statut == S.SOUMISE:
                return d
            d.prendre_en_charge(org)
            if statut == S.EN_ETUDE:
                return d
            d.proposer_devis(Decimal(budget), "Devis tout compris : lieu, traiteur, son et lumière.")
            if statut == S.DEVIS_PROPOSE:
                return d
            if statut == S.DEVIS_REFUSE:
                d.refuser_devis("Le budget dépasse nos prévisions.")
                return d
            d.accepter_devis()
            if statut == S.EN_ORGANISATION:
                debut = (now + timedelta(days=jours)).replace(hour=19)
                e, _ = Evenement.objects.get_or_create(titre=titre, defaults=dict(
                    categorie=cats[cat], lieu=lieux["sbs"], organisateur=org, client=client, date_debut=debut,
                    date_fin=debut + timedelta(hours=5), capacite=invites, prix=0, description=d.description))
                d.lier_evenement(e)
            return d

        demande("Fiançailles Ben Salah", "Mariage", 90, 80, "9000", S.SOUMISE)
        demande("Séminaire annuel Ben Salah & Co", "Conférence", 75, 60, "15000", S.EN_ETUDE)
        demande("Gala des 10 ans de l'entreprise", "Gala", 120, 200, "40000", S.DEVIS_PROPOSE)
        demande("Soirée d'anniversaire", "Gala", 45, 50, "6000", S.ACCEPTEE)
        demande("Concert privé", "Concert", 100, 150, "25000", S.DEVIS_REFUSE)
        demande("Festival de quartier", "Festival", 30, 400, "5000", S.REFUSEE)
        demande("Brunch de printemps", "Mariage", 20, 30, "2000", S.ANNULEE)
        demande("Mariage Mehdi & Salma", "Mariage", 150, 180, "60000", S.EN_ORGANISATION)
