"""Tâche 25 : préavis et désactivation des comptes inactifs (à planifier une fois par jour, voir README).

    python manage.py cycle_vie_comptes                 # envoie les préavis, désactive les comptes arrivés à échéance
    python manage.py cycle_vie_comptes --simulation    # n'écrit rien, affiche ce qui serait fait
    python manage.py cycle_vie_comptes --verbosite 2   # détail compte par compte
"""
from django.core.management.base import BaseCommand

from utilisateurs import cycle_vie


class Command(BaseCommand):
    help = "Envoie les préavis d'inactivité et désactive les comptes inactifs (idempotent)."

    def add_arguments(self, parser):
        parser.add_argument("--simulation", action="store_true", help="N'écrit rien et n'envoie aucun e-mail.")
        parser.add_argument("--verbosite", type=int, choices=(0, 1, 2), default=1,
                            help="0 : rien, 1 : récapitulatif (défaut), 2 : détail par compte.")

    def handle(self, *args, simulation=False, verbosite=1, **options):
        bilan = cycle_vie.executer(simulation=simulation)
        if verbosite >= 2:
            for compte, echeance in bilan.preavis:
                self.stdout.write(f"  préavis   : {compte.username} (désactivation prévue le {echeance:%d/%m/%Y})")
            for compte in bilan.desactives:
                self.stdout.write(f"  désactivé : {compte.username}")
        for compte, erreur in bilan.erreurs:
            self.stderr.write(f"  erreur    : {compte.username} : {erreur}")
        if verbosite >= 1:
            prefixe = "[simulation] " if simulation else ""
            verbe = ("serait prévenu", "seraient prévenus", "serait désactivé", "seraient désactivés") if simulation \
                else ("prévenu", "prévenus", "désactivé", "désactivés")
            p, d = len(bilan.preavis), len(bilan.desactives)
            self.stdout.write(self.style.SUCCESS(
                f"{prefixe}Cycle de vie : {p} compte{'s' if p > 1 else ''} {verbe[1] if p > 1 else verbe[0]}, "
                f"{d} compte{'s' if d > 1 else ''} {verbe[3] if d > 1 else verbe[2]}"
                f"{f', {len(bilan.erreurs)} erreur(s)' if bilan.erreurs else ''}."))
