from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from app.models import SubscriptionPlan


class PublicPagesTests(TestCase):
    def test_public_pages_return_200(self):
        routes = (
            "public-plataform",
            "public-solutions",
            "public-resources",
            "public-prices",
            "public-terms",
        )
        for name in routes:
            with self.subTest(route=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)

    def test_navbar_links_resolve(self):
        home = self.client.get(reverse("public-home"))
        self.assertEqual(home.status_code, 200)
        expected = {
            "Plataforma": reverse("public-plataform"),
            "Soluções": reverse("public-solutions"),
            "Recursos": reverse("public-resources"),
            "Planos": reverse("public-prices"),
        }
        for label, path in expected.items():
            with self.subTest(label=label):
                self.assertContains(home, f'href="{path}"')
                self.assertContains(home, label)
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)

        self.assertContains(home, f'href="{reverse("public-terms")}"')

    def test_plans_page_lists_database_plans(self):
        SubscriptionPlan.objects.create(
            code="equipe",
            name="Equipe",
            monthly_price=Decimal("19.90"),
            is_active=True,
            sort_order=3,
        )
        SubscriptionPlan.objects.create(
            code="oculto",
            name="Oculto",
            monthly_price=Decimal("9.90"),
            is_active=False,
            sort_order=4,
        )

        response = self.client.get(reverse("public-prices"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Padrão")
        self.assertContains(response, "R$ 49,90/mês")
        self.assertContains(response, "Premium")
        self.assertContains(response, "R$ 99,90/mês")
        self.assertContains(response, "Equipe")
        self.assertContains(response, "R$ 19,90/mês")
        self.assertNotContains(response, "Oculto")
        self.assertContains(response, reverse("public-register-admin-plan"))

    def test_terms_page_is_marked_as_draft(self):
        response = self.client.get(reverse("public-terms"))
        self.assertContains(response, "Rascunho")
        self.assertContains(response, "revisado por um advogado")
        self.assertContains(response, "Uso da plataforma")
        self.assertContains(response, "Privacidade e LGPD")
        self.assertContains(response, "Pagamentos")
        self.assertContains(response, "Cancelamento")

    def test_login_page_links_to_password_reset(self):
        response = self.client.get(reverse("public-login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Esqueceu sua senha?")
        self.assertContains(response, f'href="{reverse("password_reset")}"')
