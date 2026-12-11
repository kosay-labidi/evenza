import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Ressource

GIF_1X1 = (
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00"
    b",\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
)
MEDIA_TEST = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=MEDIA_TEST)
class PhotoTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_TEST, ignore_errors=True)

    def donnees(self, photo=None):
        d = {"nom": "Chaises", "categorie": "mobilier", "quantite_totale": 10, "etat": "bon"}
        if photo is not None:
            d["photo"] = photo
        return d

    def test_ajout_avec_photo(self):
        photo = SimpleUploadedFile("chaise.gif", GIF_1X1, content_type="image/gif")
        r = self.client.post(reverse("ressources:creer"), self.donnees(photo))
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Ressource.objects.get(nom="Chaises").photo)

    def test_fichier_non_image_refuse(self):
        faux = SimpleUploadedFile("note.txt", b"ceci n'est pas une image", content_type="text/plain")
        r = self.client.post(reverse("ressources:creer"), self.donnees(faux))
        self.assertEqual(r.status_code, 200)  # le formulaire est réaffiché avec une erreur
        self.assertFalse(Ressource.objects.filter(nom="Chaises").exists())

    def test_ajout_sans_photo_reste_possible(self):
        r = self.client.post(reverse("ressources:creer"), self.donnees())
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Ressource.objects.get(nom="Chaises").photo)
