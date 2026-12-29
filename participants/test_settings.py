"""Réglages réservés aux tests du module Participants (jamais utilisés en production) :
hachage rapide, e-mails en mémoire (aucun envoi réel), documents dans un dossier temporaire.
Usage : ``python manage.py test participants --settings=participants.test_settings``"""
import tempfile

from evenza.settings import *  # noqa: F401,F403

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
PARTICIPANTS_DOCUMENTS_ROOT = tempfile.mkdtemp(prefix="evenza_docs_test_")
