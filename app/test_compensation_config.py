from datetime import date
from decimal import Decimal

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from app.models import CompensationHistory, EmployeeProfile, Membership, User, Workspace
from app.workspace_session import SESSION_ADMIN_WORKSPACE_KEY


class AdminConfigCompensationTabTests(TestCase):
    """Aba Remuneração: criação de salário fixo e por hora e exibição na lista."""

    def setUp(self):
        self.owner = User.objects.create_user(
            email="owner.comp@example.com",
            password="x",
            first_name="Dona",
            platform_role=User.PlatformRole.ADMIN,
        )
        self.ws = Workspace.objects.create(owner=self.owner, workspace_name="WSComp")
        self.member = User.objects.create_user(
            email="member.comp@example.com",
            password="x",
            first_name="Mia",
            last_name="Comp",
        )
        Membership.objects.create(user=self.member, workspace=self.ws, role="user")
        self.profile = EmployeeProfile.objects.create(
            user=self.member, workspace=self.ws, hire_date=date(2024, 1, 1)
        )
        self.client.force_login(self.owner)
        session = self.client.session
        session[SESSION_ADMIN_WORKSPACE_KEY] = self.ws.pk
        session.save()
        self.url = reverse("admin-config")

    def _create_payload(self, **overrides):
        data = {
            "action": "create_compensation_history",
            "ch_create-employee_profile": self.profile.pk,
            "ch_create-compensation_type": "monthly",
            "ch_create-monthly_salary": "4000.00",
            "ch_create-hourly_rate": "",
            "ch_create-estimated_monthly_hours": "160",
            "ch_create-start_date": "2026-01-01",
            "ch_create-end_date": "",
        }
        data.update(overrides)
        return data

    def test_form_offers_only_fixed_or_hourly_with_estimated_hours(self):
        response = self.client.get(self.url)
        self.assertContains(response, "Salário fixo")
        self.assertContains(response, "Por hora (variável)")
        self.assertContains(response, "Salário base (mensal)")
        self.assertContains(response, "Horas estimadas por mês")
        self.assertContains(response, 'name="ch_create-compensation_type"', count=2)
        self.assertNotContains(response, "monthly_salary_is_fixed")
        self.assertNotContains(response, "monthly_reference_hours")

    def test_creates_fixed_salary_and_lists_derived_hourly_rate(self):
        response = self.client.post(self.url, self._create_payload())
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response["Location"], self.url + "#admin-config-ws-remuneracao"
        )
        ch = CompensationHistory.objects.get(employee_profile=self.profile)
        self.assertEqual(
            ch.compensation_type, CompensationHistory.CompensationType.MONTHLY
        )
        self.assertEqual(ch.estimated_monthly_hours, Decimal("160.00"))

        page = self.client.get(self.url)
        self.assertContains(page, "Salário base R$ 4.000,00")
        self.assertContains(page, "160 h/mês estimadas")
        self.assertContains(page, "≈ R$ 25,00 por hora")
        self.assertContains(page, 'data-estimated-monthly-hours="160.00"')

    def test_creates_hourly_with_estimate_and_lists_monthly_total(self):
        response = self.client.post(
            self.url,
            self._create_payload(
                **{
                    "ch_create-compensation_type": "hourly",
                    "ch_create-monthly_salary": "",
                    "ch_create-hourly_rate": "50.00",
                    "ch_create-estimated_monthly_hours": "120",
                }
            ),
        )
        self.assertEqual(response.status_code, 302)
        page = self.client.get(self.url)
        self.assertContains(page, "R$ 50,00 por hora")
        self.assertContains(page, "≈ R$ 6.000,00 por mês")

    def test_fixed_salary_without_hours_reopens_dialog_with_error(self):
        response = self.client.post(
            self.url, self._create_payload(**{"ch_create-estimated_monthly_hours": ""})
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(CompensationHistory.objects.exists())
        self.assertContains(response, "Informe as horas estimadas por mês")
        self.assertContains(
            response, 'data-admin-config-force-hash="#admin-config-ws-remuneracao"'
        )

    def test_updates_fixed_salary_to_hourly(self):
        ch = CompensationHistory.objects.create(
            employee_profile=self.profile,
            compensation_type=CompensationHistory.CompensationType.MONTHLY,
            monthly_salary=Decimal("4000.00"),
            estimated_monthly_hours=Decimal("160.00"),
            start_date=date(2026, 1, 1),
        )
        response = self.client.post(
            self.url,
            {
                "action": "update_compensation_history",
                "compensation_history_id": ch.pk,
                "ch_edit-employee_profile": self.profile.pk,
                "ch_edit-compensation_type": "hourly",
                "ch_edit-monthly_salary": "4000.00",
                "ch_edit-hourly_rate": "35.00",
                "ch_edit-estimated_monthly_hours": "",
                "ch_edit-start_date": "2026-01-01",
                "ch_edit-end_date": "",
            },
        )
        self.assertEqual(response.status_code, 302)
        ch.refresh_from_db()
        self.assertEqual(
            ch.compensation_type, CompensationHistory.CompensationType.HOURLY
        )
        self.assertEqual(ch.hourly_rate, Decimal("35.00"))
        self.assertIsNone(ch.monthly_salary)
        self.assertIsNone(ch.estimated_monthly_hours)


class CompensationEstimatedHoursMigrationTests(TransactionTestCase):
    """0027: preenche ``estimated_monthly_hours`` a partir dos campos antigos."""

    migrate_from = [("app", "0026_seed_subscription_plans")]
    migrate_to = [("app", "0027_compensation_estimated_monthly_hours")]

    def setUp(self):
        executor = MigrationExecutor(connection)
        executor.migrate(self.migrate_from)
        old_apps = executor.loader.project_state(self.migrate_from).apps
        OldUser = old_apps.get_model("app", "User")
        OldWorkspace = old_apps.get_model("app", "Workspace")
        OldProfile = old_apps.get_model("app", "EmployeeProfile")
        OldCompensation = old_apps.get_model("app", "CompensationHistory")

        owner = OldUser.objects.create(email="owner.mig@example.com", password="x")
        workspace = OldWorkspace.objects.create(owner=owner, workspace_name="WSMig")

        def compensation(email, **fields):
            user = OldUser.objects.create(email=email, password="x")
            profile = OldProfile.objects.create(
                user=user, workspace=workspace, hire_date=date(2024, 1, 1)
            )
            return OldCompensation.objects.create(
                employee_profile=profile, start_date=date(2024, 1, 1), **fields
            ).pk

        self.fixed_pk = compensation(
            "fixed.mig@example.com",
            compensation_type="monthly",
            monthly_salary=Decimal("4000.00"),
            monthly_salary_is_fixed=True,
        )
        self.reference_pk = compensation(
            "reference.mig@example.com",
            compensation_type="monthly",
            monthly_salary=Decimal("3520.00"),
            monthly_salary_is_fixed=False,
            monthly_reference_hours=Decimal("176.00"),
        )
        self.hourly_pk = compensation(
            "hourly.mig@example.com",
            compensation_type="hourly",
            hourly_rate=Decimal("50.00"),
        )

        executor = MigrationExecutor(connection)
        executor.migrate(self.migrate_to)
        self.new_apps = executor.loader.project_state(self.migrate_to).apps

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())

    def test_backfill_keeps_reference_hours_and_defaults_legacy_fixed_to_160(self):
        NewCompensation = self.new_apps.get_model("app", "CompensationHistory")
        hours = dict(
            NewCompensation.objects.values_list("pk", "estimated_monthly_hours")
        )
        self.assertEqual(hours[self.reference_pk], Decimal("176.00"))
        self.assertEqual(hours[self.fixed_pk], Decimal("160.00"))
        self.assertIsNone(hours[self.hourly_pk])
