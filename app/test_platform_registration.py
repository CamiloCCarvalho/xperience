from django.test import TestCase, override_settings
from django.urls import reverse

from app.models import User

VALID_PASSWORD = "CorrectHorse1"


class PublicAdminRegistrationClosedTests(TestCase):
    def test_register_routes_return_404(self):
        for name in ("public-register", "public-register-admin-plan"):
            with self.subTest(route=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 404)

    def test_home_post_register_does_not_create_user(self):
        response = self.client.post(
            reverse("public-home"),
            {
                "form": "register",
                "full_name": "Atacante",
                "email": "atacante@example.com",
                "password": VALID_PASSWORD,
                "password_confirm": VALID_PASSWORD,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(email="atacante@example.com").exists())

    def test_prices_page_hides_signup_cta(self):
        response = self.client.get(reverse("public-prices"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, reverse("public-register-admin-plan"))
        self.assertNotContains(response, "Criar conta")

    def test_public_header_hides_cadastro_button(self):
        response = self.client.get(reverse("public-home"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, ">Cadastro</button>")


@override_settings(ALLOW_PUBLIC_ADMIN_REGISTRATION=True)
class PublicAdminRegistrationOpenSmokeTests(TestCase):
    def test_register_page_accessible_when_enabled(self):
        response = self.client.get(reverse("public-register"))
        self.assertEqual(response.status_code, 200)
