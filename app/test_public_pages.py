from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from app.models import SubscriptionPlan, User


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


class PublicLoginModalTests(TestCase):
    PAGES_WITH_MODAL = (
        "public-home",
        "public-plataform",
        "public-solutions",
        "public-resources",
        "public-prices",
        "public-terms",
        "public-login",
        "public-register",
    )

    def setUp(self):
        self.password = "CorrectHorse1"
        self.admin_user = User.objects.create_user(
            email="modal.admin@example.com",
            password=self.password,
            first_name="Modal",
            platform_role=User.PlatformRole.ADMIN,
        )

    def test_every_public_page_renders_login_modal_once(self):
        for name in self.PAGES_WITH_MODAL:
            with self.subTest(route=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, 'id="login-modal"', count=1)
                self.assertContains(response, 'data-auth-target="login-modal"', count=1)
                self.assertContains(response, 'name="login-email"', count=1)
                self.assertContains(response, "public_home_auth_modal.js", count=1)
                self.assertContains(response, f'action="{reverse("public-home")}"')

    def test_page_without_auth_buttons_has_no_login_modal(self):
        response = self.client.get(reverse("public-register-admin-plan"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'id="login-modal"')
        self.assertNotContains(response, "public_home_auth_modal.js")

    def test_modal_login_post_authenticates_and_redirects(self):
        response = self.client.post(
            reverse("public-home"),
            {
                "form": "login",
                "login-email": self.admin_user.email,
                "login-password": self.password,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("admin-workspaces"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.admin_user.pk)

    def test_modal_login_post_with_wrong_password_reopens_modal_with_error(self):
        response = self.client.post(
            reverse("public-home"),
            {
                "form": "login",
                "login-email": self.admin_user.email,
                "login-password": "errada",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="login-modal"', count=1)
        self.assertContains(response, "Email ou senha inválidos.")
        self.assertContains(response, "showLogin: true")
        self.assertNotIn("_auth_user_id", self.client.session)
