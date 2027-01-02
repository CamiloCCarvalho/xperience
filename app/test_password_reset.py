import re

from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from app.models import User

OLD_PASSWORD = "SenhaAntiga9"
NEW_PASSWORD = "SenhaNovaForte8"
RESET_LINK_RE = re.compile(r"https?://[^/]+(/password-reset/[^/\s]+/[^/\s]+/)")
CSRF_TOKEN_RE = re.compile(rb'name="csrfmiddlewaretoken" value="[^"]+"')


class PasswordResetFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="membro.reset@example.com",
            password=OLD_PASSWORD,
            first_name="Membro",
            last_name="Reset",
        )
        self.request_url = reverse("password_reset")
        self.done_url = reverse("password_reset_done")

    def _request_reset(self, email: str):
        return self.client.post(self.request_url, {"email": email})

    def _reset_path_from_email(self) -> str:
        self.assertEqual(len(mail.outbox), 1)
        match = RESET_LINK_RE.search(mail.outbox[0].body)
        self.assertIsNotNone(match)
        assert match is not None
        return match.group(1)

    def test_home_login_link_points_to_password_reset(self):
        response = self.client.get(reverse("public-home"))
        self.assertContains(response, f'href="{self.request_url}"')
        self.assertContains(response, "Esqueceu sua senha?")

    def test_request_page_is_in_portuguese(self):
        response = self.client.get(self.request_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Recuperar senha")
        self.assertContains(response, "Enviar link")

    def test_known_email_sends_message_with_valid_link(self):
        response = self._request_reset(self.user.email)
        self.assertRedirects(response, self.done_url)
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, [self.user.email])
        self.assertIn("Recuperação de senha", message.subject)
        self.assertIn("redefinir a senha", message.body)

        confirm = self.client.get(self._reset_path_from_email(), follow=True)
        self.assertEqual(confirm.status_code, 200)
        self.assertContains(confirm, "Nova senha")
        self.assertTrue(confirm.context["validlink"])

    def test_unknown_email_gets_the_same_response_and_sends_nothing(self):
        known = self._request_reset(self.user.email)
        mail.outbox.clear()
        unknown = self._request_reset("ninguem.reset@example.com")

        self.assertEqual(known.status_code, unknown.status_code)
        self.assertEqual(known.url, unknown.url)
        self.assertEqual(len(mail.outbox), 0)

        known_done = self.client.get(self.done_url)
        unknown_done = self.client.get(self.done_url)
        self.assertEqual(known_done.status_code, 200)
        # O header público traz o modal de login, cujo token CSRF é mascarado a cada render.
        self.assertEqual(
            CSRF_TOKEN_RE.sub(b"", known_done.content),
            CSRF_TOKEN_RE.sub(b"", unknown_done.content),
        )
        self.assertContains(known_done, "Se existir uma conta com esse email")

    def test_user_can_set_new_password_and_log_in(self):
        self._request_reset(self.user.email)
        confirm = self.client.get(self._reset_path_from_email(), follow=True)
        set_password_url = confirm.request["PATH_INFO"]

        response = self.client.post(
            set_password_url,
            {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD},
        )
        self.assertRedirects(response, reverse("password_reset_complete"))

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(NEW_PASSWORD))
        self.assertFalse(self.user.check_password(OLD_PASSWORD))

        old_login = self.client.post(
            reverse("public-login"),
            {"email": self.user.email, "password": OLD_PASSWORD},
        )
        self.assertEqual(old_login.status_code, 200)
        self.assertContains(old_login, "Email ou senha inválidos.")

        new_login = self.client.post(
            reverse("public-login"),
            {"email": self.user.email, "password": NEW_PASSWORD},
        )
        self.assertEqual(new_login.status_code, 302)
        self.assertTrue(new_login.wsgi_request.user.is_authenticated)

    def test_invalid_token_cannot_change_password(self):
        uid = urlsafe_base64_encode(force_bytes(self.user.pk))
        response = self.client.get(
            reverse(
                "password_reset_confirm",
                kwargs={"uidb64": uid, "token": "token-invalido"},
            ),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Link inválido")
        self.assertFalse(response.context["validlink"])

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(OLD_PASSWORD))

    @override_settings(PASSWORD_RESET_TIMEOUT=-1)
    def test_expired_token_cannot_change_password(self):
        uid = urlsafe_base64_encode(force_bytes(self.user.pk))
        token = default_token_generator.make_token(self.user)
        response = self.client.get(
            reverse("password_reset_confirm", kwargs={"uidb64": uid, "token": token}),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Link inválido")
        self.assertFalse(response.context["validlink"])

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(OLD_PASSWORD))
