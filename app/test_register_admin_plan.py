from datetime import timedelta

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from app.models import PaymentMethod, User


VALID_CARD = "4111111111111111"
VALID_CARD_SPACED = "4111 1111 1111 1111"
VALID_CPF = "529.982.247-25"
VALID_PASSWORD = "CorrectHorse1"


def _future_expiry(months_ahead: int = 18) -> str:
    target = timezone.now() + timedelta(days=30 * months_ahead)
    return f"{target.month:02d}/{target.year % 100:02d}"


def _payload(**overrides):
    data = {
        "full_name": "Ana Silva",
        "email": "ana.plan@example.com",
        "password": VALID_PASSWORD,
        "password_confirm": VALID_PASSWORD,
        "card_number": VALID_CARD,
        "expiry_date": _future_expiry(),
        "cvv": "123",
        "card_holder_name": "ANA SILVA",
        "cpf": VALID_CPF,
        "plan": "standard",
    }
    data.update(overrides)
    return data


@override_settings(ALLOW_PUBLIC_ADMIN_REGISTRATION=True)
class RegisterAdminPlanTests(TestCase):
    def setUp(self):
        self.url = reverse("public-register-admin-plan")

    def _assert_no_signup(self, email="ana.plan@example.com"):
        self.assertFalse(User.objects.filter(email=email).exists())
        self.assertEqual(PaymentMethod.objects.count(), 0)

    def test_get_renders_same_payment_fields(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="number_credit_card"')
        self.assertContains(response, 'id="expiry_date"')
        self.assertContains(response, 'id="cvv"')
        self.assertContains(response, 'id="titular_name"')
        self.assertContains(response, 'id="cpf"')
        self.assertContains(response, 'name="plan"')
        self.assertContains(response, "Criar conta")

    def test_valid_signup_creates_user_and_payment_without_cvv_or_pan(self):
        expiry = _future_expiry()
        response = self.client.post(self.url, _payload(expiry_date=expiry, card_number=VALID_CARD_SPACED))
        self.assertEqual(response.status_code, 302)

        user = User.objects.get(email="ana.plan@example.com")
        self.assertEqual(user.platform_role, User.PlatformRole.ADMIN)
        self.assertEqual(user.card_last4, "1111")
        self.assertEqual(user.card_brand, "visa")
        self.assertEqual(user.card_holder_name, "ANA SILVA")
        self.assertEqual(user.card_hash, "")
        self.assertEqual(user.card_expiry_month, int(expiry[:2]))
        self.assertEqual(user.card_expiry_year, 2000 + int(expiry[-2:]))

        method = PaymentMethod.objects.get(user=user)
        self.assertEqual(method.card_last4, "1111")
        self.assertEqual(method.plan, "standard")
        self.assertEqual(method.holder_name, "ANA SILVA")
        self.assertTrue(method.token)
        self.assertNotIn(VALID_CARD, method.token)
        self.assertNotIn("123", method.token)
        self.assertEqual(method.cpf_masked, "***.***.***-25")
        self.assertNotIn("52998224725", method.cpf_masked)

        stored = " ".join(
            [
                user.card_hash,
                user.card_last4,
                user.card_holder_name,
                method.token,
                method.holder_name,
                method.card_last4,
                method.cpf_masked,
                method.plan,
            ]
        )
        self.assertNotIn(VALID_CARD, stored)
        self.assertNotIn("52998224725", stored)

    def test_non_numeric_expiry_is_form_error_and_does_not_create_user(self):
        response = self.client.post(self.url, _payload(expiry_date="ab/cd"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Validade inválida")
        self._assert_no_signup()

        retry = self.client.post(self.url, _payload())
        self.assertEqual(retry.status_code, 302)
        self.assertTrue(User.objects.filter(email="ana.plan@example.com").exists())

    def test_rejects_non_numeric_card(self):
        response = self.client.post(self.url, _payload(card_number="abc"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Número do cartão inválido.")
        self._assert_no_signup()

    def test_rejects_too_long_card(self):
        response = self.client.post(self.url, _payload(card_number="1" * 25))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Número do cartão inválido.")
        self._assert_no_signup()

    def test_rejects_card_failing_luhn(self):
        response = self.client.post(self.url, _payload(card_number="4111111111111112"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Número do cartão inválido.")
        self._assert_no_signup()

    def test_rejects_invalid_month(self):
        response = self.client.post(self.url, _payload(expiry_date="13/30"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Mês de validade inválido.")
        self._assert_no_signup()

    def test_rejects_expired_card(self):
        response = self.client.post(self.url, _payload(expiry_date="01/20"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Cartão expirado.")
        self._assert_no_signup()

    def test_rejects_invalid_cvv(self):
        response = self.client.post(self.url, _payload(cvv="12"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "CVV inválido.")
        self._assert_no_signup()

    def test_rejects_invalid_cpf(self):
        response = self.client.post(self.url, _payload(cpf="111.111.111-11"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "CPF inválido.")
        self._assert_no_signup()

    def test_rejects_missing_holder_name(self):
        response = self.client.post(self.url, _payload(card_holder_name=""))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Informe o nome no cartão.")
        self._assert_no_signup()

    def test_rejects_missing_plan(self):
        payload = _payload()
        payload.pop("plan")
        response = self.client.post(self.url, payload)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Selecione um plano.")
        self._assert_no_signup()

    def test_invalid_plan_error_is_shown(self):
        response = self.client.post(self.url, _payload(plan="enterprise"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Selecione um plano válido.")
        self._assert_no_signup()

    def test_missing_payment_fields_are_rejected(self):
        payload = _payload()
        for key in ("card_number", "expiry_date", "cvv", "card_holder_name", "cpf", "plan"):
            payload.pop(key)
        response = self.client.post(self.url, payload)
        self.assertEqual(response.status_code, 200)
        self._assert_no_signup()
        self.assertContains(response, "Informe o número do cartão.")
        self.assertContains(response, "Informe a validade do cartão.")
        self.assertContains(response, "Informe o CVV.")
        self.assertContains(response, "Informe o nome no cartão.")
        self.assertContains(response, "Informe o CPF do titular.")
        self.assertContains(response, "Selecione um plano.")

    def test_short_expiry_is_accepted(self):
        response = self.client.post(self.url, _payload(expiry_date="1/30"))
        self.assertEqual(response.status_code, 302)
        user = User.objects.get(email="ana.plan@example.com")
        self.assertEqual(user.card_expiry_month, 1)
        self.assertEqual(user.card_expiry_year, 2030)

    def test_repopulates_safe_fields_but_not_card_or_cvv(self):
        response = self.client.post(
            self.url,
            _payload(
                expiry_date="13/30",
                card_holder_name="ANA SILVA",
                cpf=VALID_CPF,
                plan="premium",
                card_number=VALID_CARD,
                cvv="123",
            ),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'value="13/30"')
        self.assertContains(response, 'value="ANA SILVA"')
        self.assertContains(response, f'value="{VALID_CPF}"')
        self.assertContains(response, 'value="premium"')
        self.assertContains(response, "checked")
        self.assertNotContains(response, VALID_CARD)
        self.assertNotContains(response, 'id="cvv" name="cvv" class="auth-input"\n                                placeholder="123" inputmode="numeric" maxlength="4" autocomplete="cc-csc" value=')
        html = response.content.decode()
        self.assertNotIn(f'value="{VALID_CARD}"', html)
        self.assertRegex(html, r'id="cvv"[^>]*>')
        cvv_tag = html.split('id="cvv"', 1)[1].split(">", 1)[0]
        self.assertNotIn("value=", cvv_tag)
        card_tag = html.split('id="number_credit_card"', 1)[1].split(">", 1)[0]
        self.assertNotIn("value=", card_tag)

    def test_simple_register_still_works_without_payment(self):
        response = self.client.post(
            reverse("public-register"),
            {
                "full_name": "Bruno Costa",
                "email": "bruno@example.com",
                "password": VALID_PASSWORD,
                "password_confirm": VALID_PASSWORD,
            },
        )
        self.assertEqual(response.status_code, 302)
        user = User.objects.get(email="bruno@example.com")
        self.assertEqual(user.platform_role, User.PlatformRole.ADMIN)
        self.assertEqual(PaymentMethod.objects.filter(user=user).count(), 0)
        self.assertEqual(user.card_hash, "")


class LoginNextRedirectTests(TestCase):
    def setUp(self):
        self.password = VALID_PASSWORD
        self.user = User.objects.create_user(
            email="login.admin@example.com",
            password=self.password,
            first_name="Login",
            platform_role=User.PlatformRole.ADMIN,
        )

    def test_login_rejects_external_next_url(self):
        response = self.client.post(
            reverse("public-login") + "?next=https://evil.example/phish",
            {"email": self.user.email, "password": self.password},
        )
        self.assertEqual(response.status_code, 302)
        self.assertNotIn("evil.example", response["Location"])
        self.assertEqual(response["Location"], reverse("admin-workspaces"))

    def test_login_allows_internal_next_url(self):
        next_path = reverse("admin-workspaces")
        response = self.client.post(
            reverse("public-login") + f"?next={next_path}",
            {"email": self.user.email, "password": self.password},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], next_path)
