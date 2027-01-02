from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from app.admin_dashboard_data import (
    build_admin_dashboard,
    restrict_dashboard_for_access,
)
from app.models import (
    Client,
    CompensationHistory,
    EmployeeProfile,
    FinancialEntry,
    Membership,
    User,
    UserClient,
    WorkSchedule,
    Workspace,
)
from app.workspace_access import (
    ACTION_DENIED_MESSAGE,
    moderator_access,
    normalize_permissions,
    owner_access,
    set_member_access,
    stored_permissions,
)
from app.workspace_session import (
    SESSION_ADMIN_WORKSPACE_KEY,
    SESSION_MEMBER_WORKSPACE_KEY,
)

ALL_PERMISSIONS = (
    "dashboard.view",
    "financeiro.manage",
    "remuneracao.manage",
    "equipe.manage",
    "estrutura.manage",
    "cadastros.manage",
)


class WorkspaceAccessTestBase(TestCase):
    """Dono, um moderador, um segundo moderador e um membro comum no mesmo workspace."""

    def setUp(self):
        self.owner = User.objects.create_user(
            email="owner.access@example.com",
            password="x",
            first_name="Olga",
            platform_role=User.PlatformRole.ADMIN,
        )
        self.ws = Workspace.objects.create(owner=self.owner, workspace_name="WSAccess")
        self.moderator = User.objects.create_user(
            email="mod.access@example.com", password="x", first_name="Moa"
        )
        self.other_moderator = User.objects.create_user(
            email="mod2.access@example.com", password="x", first_name="Mel"
        )
        self.member = User.objects.create_user(
            email="member.access@example.com", password="x", first_name="Mia"
        )
        self.moderator_membership = Membership.objects.create(
            user=self.moderator, workspace=self.ws, role=Membership.ROLE_USER
        )
        self.other_moderator_membership = Membership.objects.create(
            user=self.other_moderator,
            workspace=self.ws,
            role=Membership.ROLE_MODERATOR,
            permissions=["equipe.view", "equipe.manage"],
        )
        self.member_membership = Membership.objects.create(
            user=self.member, workspace=self.ws, role=Membership.ROLE_USER
        )

    def _login_owner(self):
        self.client.force_login(self.owner)
        session = self.client.session
        session[SESSION_ADMIN_WORKSPACE_KEY] = self.ws.pk
        session.save()

    def _login_member_area(self, user):
        self.client.force_login(user)
        session = self.client.session
        session[SESSION_MEMBER_WORKSPACE_KEY] = self.ws.pk
        session.save()

    def _login_moderator(self, *permissions):
        set_member_access(
            self.moderator_membership,
            role=Membership.ROLE_MODERATOR,
            permissions=permissions,
        )
        self._login_member_area(self.moderator)

    def _profile(self, user) -> EmployeeProfile:
        return EmployeeProfile.objects.create(
            user=user, workspace=self.ws, hire_date=date(2024, 1, 1)
        )

    def _compensation(self, profile) -> CompensationHistory:
        return CompensationHistory.objects.create(
            employee_profile=profile,
            compensation_type=CompensationHistory.CompensationType.HOURLY,
            hourly_rate=Decimal("50.00"),
            start_date=date(2026, 1, 1),
        )


class PermissionRulesTests(WorkspaceAccessTestBase):
    """Regras do serviço ``app.workspace_access``, sem passar pelas views."""

    def test_normalize_makes_manage_imply_view_in_registry_order(self):
        self.assertEqual(
            normalize_permissions(
                ["cadastros.manage", "dashboard.view", " financeiro.view "]
            ),
            ["dashboard.view", "financeiro.view", "cadastros.view", "cadastros.manage"],
        )

    def test_normalize_rejects_unknown_sector_and_level(self):
        for permission in ("mural.view", "dashboard.manage", "financeiro.delete"):
            with self.subTest(permission=permission):
                with self.assertRaises(ValidationError):
                    normalize_permissions([permission])

    def test_moderator_needs_at_least_one_sector(self):
        with self.assertRaises(ValidationError):
            set_member_access(
                self.member_membership, role=Membership.ROLE_MODERATOR, permissions=[]
            )
        self.member_membership.refresh_from_db()
        self.assertEqual(self.member_membership.role, Membership.ROLE_USER)

    def test_rejects_roles_outside_member_and_moderator(self):
        for role in ("admin", "manager", ""):
            with self.subTest(role=role):
                with self.assertRaises(ValidationError):
                    set_member_access(
                        self.member_membership,
                        role=role,
                        permissions=["dashboard.view"],
                    )

    def test_owner_membership_cannot_be_changed(self):
        owner_membership = Membership.objects.create(
            user=self.owner, workspace=self.ws, role="admin"
        )
        with self.assertRaises(ValidationError):
            set_member_access(
                owner_membership,
                role=Membership.ROLE_MODERATOR,
                permissions=["dashboard.view"],
            )

    def test_demotion_clears_permissions(self):
        set_member_access(
            self.member_membership,
            role=Membership.ROLE_MODERATOR,
            permissions=["financeiro.manage"],
        )
        self.member_membership.refresh_from_db()
        self.assertEqual(
            self.member_membership.permissions, ["financeiro.view", "financeiro.manage"]
        )

        set_member_access(
            self.member_membership,
            role=Membership.ROLE_USER,
            permissions=["financeiro.manage"],
        )
        self.member_membership.refresh_from_db()
        self.assertEqual(self.member_membership.role, Membership.ROLE_USER)
        self.assertEqual(self.member_membership.permissions, [])
        self.assertIsNone(moderator_access(self.member, self.ws))

    def test_stored_permissions_ignore_stale_values_and_regular_members(self):
        self.other_moderator_membership.permissions = [
            "equipe.view",
            "setor_antigo.view",
        ]
        self.assertEqual(
            stored_permissions(self.other_moderator_membership),
            frozenset({"equipe.view"}),
        )
        # Permissões gravadas num vínculo de membro comum não valem nada.
        self.member_membership.permissions = ["financeiro.manage"]
        self.assertEqual(stored_permissions(self.member_membership), frozenset())

    def test_moderator_access_levels_and_protected_people(self):
        set_member_access(
            self.moderator_membership,
            role=Membership.ROLE_MODERATOR,
            permissions=["financeiro.view", "equipe.manage"],
        )
        access = moderator_access(self.moderator, self.ws)
        self.assertIsNotNone(access)
        self.assertTrue(access.can_view("financeiro"))
        self.assertFalse(access.can_manage("financeiro"))
        self.assertTrue(access.can_manage("equipe"))
        self.assertFalse(access.can_view("remuneracao"))
        self.assertEqual(
            access.pages, {"dashboard": False, "home": True, "config": True}
        )
        self.assertEqual(access.landing_url, reverse("admin-home"))
        self.assertEqual(
            access.protected_user_ids,
            frozenset({self.owner.pk, self.moderator.pk, self.other_moderator.pk}),
        )
        self.assertTrue(access.can_manage_member(self.member.pk))
        self.assertFalse(access.can_manage_member(self.owner.pk))
        self.assertFalse(access.can_manage_member(self.other_moderator.pk))
        self.assertFalse(access.can_manage_member(self.moderator.pk))

    def test_owner_access_has_everything(self):
        access = owner_access(self.owner, self.ws)
        self.assertTrue(all(access.view.values()))
        self.assertTrue(all(access.manage.values()))
        self.assertEqual(access.protected_user_ids, frozenset())
        self.assertTrue(access.allows_action({}, "update_member_access"))


class OwnerAccessTests(WorkspaceAccessTestBase):
    """O dono segue com acesso total e é quem define os níveis."""

    def setUp(self):
        super().setUp()
        self._login_owner()

    def test_owner_opens_every_management_page(self):
        for url_name in (
            "admin-home",
            "admin-dashboard",
            "admin-mural",
            "admin-config",
        ):
            with self.subTest(page=url_name):
                self.assertEqual(self.client.get(reverse(url_name)).status_code, 200)

    def test_members_tab_shows_levels_and_access_dialog(self):
        response = self.client.get(reverse("admin-config"))
        self.assertContains(response, 'id="admin-config-access-dialog"')
        self.assertContains(response, 'data-sort-key="level"')
        self.assertContains(response, 'value="financeiro.manage"')
        # Dashboard é só consulta: não existe "Gerenciar" para ele.
        self.assertNotContains(response, 'value="dashboard.manage"')
        self.assertContains(
            response,
            f'data-user-id="{self.other_moderator.pk}"\n'
            f'{" " * 52}data-user-label="Mel"\n'
            f'{" " * 52}data-access-level="moderator"\n'
            f'{" " * 52}data-permissions="equipe.manage,equipe.view"',
        )
        self.assertContains(response, "data-acf-access-edit", count=3)

    def test_owner_promotes_member_to_moderator(self):
        response = self.client.post(
            reverse("admin-config"),
            {
                "action": "update_member_access",
                "user_id": self.member.pk,
                "role": Membership.ROLE_MODERATOR,
                "permissions": ["cadastros.manage", "dashboard.view"],
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response["Location"], reverse("admin-config") + "#admin-config-ws-membros"
        )
        self.member_membership.refresh_from_db()
        self.assertEqual(self.member_membership.role, Membership.ROLE_MODERATOR)
        self.assertEqual(
            self.member_membership.permissions,
            ["dashboard.view", "cadastros.view", "cadastros.manage"],
        )

    def test_owner_gets_error_for_moderator_without_sectors(self):
        response = self.client.post(
            reverse("admin-config"),
            {
                "action": "update_member_access",
                "user_id": self.member.pk,
                "role": Membership.ROLE_MODERATOR,
            },
            follow=True,
        )
        self.assertContains(response, "Selecione ao menos um setor para o moderador.")
        self.member_membership.refresh_from_db()
        self.assertEqual(self.member_membership.role, Membership.ROLE_USER)

    def test_owner_demotes_moderator(self):
        self.client.post(
            reverse("admin-config"),
            {
                "action": "update_member_access",
                "user_id": self.other_moderator.pk,
                "role": Membership.ROLE_USER,
                "permissions": ["equipe.manage"],
            },
        )
        self.other_moderator_membership.refresh_from_db()
        self.assertEqual(self.other_moderator_membership.role, Membership.ROLE_USER)
        self.assertEqual(self.other_moderator_membership.permissions, [])

    def test_owner_cannot_set_level_for_user_outside_workspace(self):
        outsider = User.objects.create_user(
            email="fora.access@example.com", password="x"
        )
        response = self.client.post(
            reverse("admin-config"),
            {
                "action": "update_member_access",
                "user_id": outsider.pk,
                "role": Membership.ROLE_MODERATOR,
                "permissions": ["dashboard.view"],
            },
            follow=True,
        )
        self.assertContains(response, "Membro não encontrado neste workspace.")
        self.assertFalse(Membership.objects.filter(user=outsider).exists())


class RegularMemberTests(WorkspaceAccessTestBase):
    """Membro comum continua fora da gestão."""

    def setUp(self):
        super().setUp()
        self._login_member_area(self.member)

    def test_management_pages_redirect_to_member_area(self):
        for url_name in (
            "admin-home",
            "admin-dashboard",
            "admin-mural",
            "admin-config",
            "admin-members-add",
        ):
            with self.subTest(page=url_name):
                response = self.client.get(reverse(url_name))
                self.assertRedirects(
                    response, reverse("user-workspaces"), fetch_redirect_response=False
                )

    def test_member_cannot_post_management_actions(self):
        response = self.client.post(
            reverse("admin-config"),
            {
                "action": "create_client",
                "cli_create-name": "Invasor",
                "cli_create-is_active": "on",
            },
        )
        self.assertRedirects(
            response, reverse("user-workspaces"), fetch_redirect_response=False
        )
        self.assertFalse(Client.objects.exists())

        response = self.client.post(
            reverse("admin-config-member-remove-membership"),
            {"user_id": self.moderator.pk},
        )
        self.assertRedirects(
            response, reverse("user-workspaces"), fetch_redirect_response=False
        )
        self.assertTrue(
            Membership.objects.filter(user=self.moderator, workspace=self.ws).exists()
        )

    def test_moderator_role_without_permissions_is_a_regular_member(self):
        Membership.objects.filter(pk=self.member_membership.pk).update(
            role=Membership.ROLE_MODERATOR, permissions=[]
        )
        response = self.client.get(reverse("admin-config"))
        self.assertRedirects(
            response, reverse("user-workspaces"), fetch_redirect_response=False
        )

    def test_member_header_has_no_management_link(self):
        response = self.client.get(reverse("user-home"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Áreas de gestão liberadas pelo gestor")


class ModeratorPageAccessTests(WorkspaceAccessTestBase):
    """O moderador só abre as áreas e vê os dados dos setores liberados."""

    def test_dashboard_only_moderator_sees_no_money(self):
        FinancialEntry.objects.create(
            workspace=self.ws,
            flow_type=FinancialEntry.FlowType.INFLOW,
            entry_kind=FinancialEntry.EntryKind.MANUAL,
            occurred_on=date.today(),
            amount=Decimal("1234.56"),
            description="Contrato sigiloso",
            approval_status=FinancialEntry.ApprovalStatus.NOT_REQUIRED,
        )
        self._login_owner()
        owner_page = self.client.get(reverse("admin-dashboard"))
        self.assertContains(owner_page, "Saldo atual (caixa)")
        self.assertContains(owner_page, "1.234,56")

        self._login_moderator("dashboard.view")
        response = self.client.get(reverse("admin-dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Saldo atual (caixa)")
        self.assertNotContains(response, "Custo da equipe no período")
        self.assertNotContains(response, "1.234,56")
        dashboard = response.context["dashboard"]
        self.assertFalse(dashboard["show_finance_kpis"])
        self.assertFalse(dashboard["show_team_cost"])
        self.assertEqual(dashboard["current_balance"], Decimal("0.00"))

    def test_restricted_dashboard_drops_finance_and_team_cost_separately(self):
        full = build_admin_dashboard(self.ws, "month_current")
        same = restrict_dashboard_for_access(
            full, can_view_finance=True, can_view_team_cost=True
        )
        self.assertIs(same, full)

        finance_only = restrict_dashboard_for_access(
            full, can_view_finance=True, can_view_team_cost=False
        )
        self.assertFalse(finance_only["show_team_cost"])
        self.assertEqual(finance_only["employee_cost_breakdown"], [])
        self.assertEqual(finance_only["show_finance_kpis"], full["show_finance_kpis"])
        # Budget de projeto cruza caixa e custo da equipe: exige os dois setores.
        self.assertFalse(finance_only["show_budget_block"])

        cost_only = restrict_dashboard_for_access(
            full, can_view_finance=False, can_view_team_cost=True
        )
        self.assertFalse(cost_only["show_finance_kpis"])
        self.assertFalse(cost_only["show_finance_trends"])
        self.assertEqual(cost_only["show_team_cost"], full["show_team_cost"])

    def test_pages_without_permission_redirect_to_first_allowed_area(self):
        self._login_moderator("dashboard.view")
        for url_name in ("admin-home", "admin-config", "admin-members-add"):
            with self.subTest(page=url_name):
                response = self.client.get(reverse(url_name))
                self.assertRedirects(
                    response, reverse("admin-dashboard"), fetch_redirect_response=False
                )

    def test_navigation_lists_only_allowed_areas_and_never_the_admin_mural(self):
        self._login_moderator("dashboard.view", "cadastros.view")
        response = self.client.get(reverse("admin-dashboard"))
        self.assertContains(response, f'href="{reverse("admin-dashboard")}"')
        self.assertContains(response, f'href="{reverse("admin-config")}"')
        self.assertContains(response, f'href="{reverse("user-home")}"')
        self.assertNotContains(response, f'href="{reverse("admin-home")}"')
        self.assertNotContains(response, f'href="{reverse("admin-mural")}"')
        self.assertNotContains(response, f'href="{reverse("admin-workspaces")}"')

    def test_config_renders_only_tabs_of_allowed_sectors(self):
        self._login_moderator("cadastros.view")
        response = self.client.get(reverse("admin-config"))
        self.assertEqual(response.status_code, 200)
        for visible in ("clientes", "projetos", "tarefas"):
            self.assertContains(response, f'id="admin-config-ws-{visible}"')
        for hidden in (
            "empresa",
            "caixa",
            "metas",
            "membros",
            "vinculo",
            "cargos",
            "remuneracao",
        ):
            self.assertNotContains(response, f'id="admin-config-ws-{hidden}"')
            self.assertNotContains(response, f'href="#admin-config-ws-{hidden}"')
        # Só consulta: sem botão de criar, sem diálogos e sem o diálogo de nível.
        self.assertNotContains(response, 'id="admin-config-cli-create-open"')
        self.assertNotContains(response, "<dialog")

    def test_manage_level_renders_create_controls(self):
        self._login_moderator("cadastros.manage")
        response = self.client.get(reverse("admin-config"))
        self.assertContains(response, 'id="admin-config-cli-create-open"')
        self.assertNotContains(response, 'id="admin-config-access-dialog"')

    def test_compensation_tab_needs_its_own_sector(self):
        self._compensation(self._profile(self.member))
        self._login_moderator("equipe.manage", "financeiro.manage", "cadastros.manage")
        response = self.client.get(reverse("admin-config"))
        self.assertNotContains(response, 'id="admin-config-ws-remuneracao"')
        self.assertNotContains(response, "R$ 50,00 por hora")
        self.assertEqual(list(response.context["compensation_history"]), [])

    def test_home_tabs_follow_structure_and_team_sectors(self):
        self._login_moderator("equipe.view")
        response = self.client.get(reverse("admin-home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="admin-tt-membros"')
        for hidden in ("templates", "expedientes", "departamentos"):
            self.assertNotContains(response, f'id="admin-tt-{hidden}"')
        self.assertNotContains(response, "data-admin-tt-ud-assign")

        self._login_moderator("estrutura.view")
        response = self.client.get(reverse("admin-home"))
        self.assertContains(response, 'id="admin-tt-templates"')
        self.assertNotContains(response, 'id="admin-tt-membros"')
        self.assertNotContains(response, 'id="admin-tt-template-create-open"')

    def test_member_header_links_to_management(self):
        self._login_moderator("cadastros.view")
        response = self.client.get(reverse("user-home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Áreas de gestão liberadas pelo gestor")
        self.assertContains(response, f'href="{reverse("admin-config")}"')

    def test_admin_mural_stays_owner_only(self):
        self._login_moderator(*ALL_PERMISSIONS)
        for url_name in ("admin-mural", "admin-mural-data"):
            with self.subTest(route=url_name):
                response = self.client.get(reverse(url_name))
                self.assertRedirects(
                    response, reverse("user-workspaces"), fetch_redirect_response=False
                )
        response = self.client.post(
            reverse("admin-mural-column-create"),
            data='{"name": "Invasora"}',
            content_type="application/json",
        )
        self.assertRedirects(
            response, reverse("user-workspaces"), fetch_redirect_response=False
        )

    def test_management_uses_the_member_area_workspace(self):
        other_ws = Workspace.objects.create(owner=self.owner, workspace_name="WSOutro")
        Membership.objects.create(
            user=self.moderator, workspace=other_ws, role=Membership.ROLE_USER
        )
        Client.objects.create(workspace=other_ws, name="Cliente do outro workspace")
        self._login_moderator("cadastros.view")

        response = self.client.get(reverse("admin-config"))
        self.assertNotContains(response, "Cliente do outro workspace")

        # No outro workspace ele é membro comum: a gestão não abre.
        session = self.client.session
        session[SESSION_MEMBER_WORKSPACE_KEY] = other_ws.pk
        session.save()
        response = self.client.get(reverse("admin-config"))
        self.assertRedirects(
            response, reverse("user-workspaces"), fetch_redirect_response=False
        )


class ModeratorActionTests(WorkspaceAccessTestBase):
    """Ações exigem ``manage`` no setor; o resto é bloqueado no servidor."""

    def _financial_entry_payload(self):
        return {
            "action": "create_financial_entry",
            "flow_type": FinancialEntry.FlowType.INFLOW,
            "occurred_on": "2026-08-01",
            "amount": "10.00",
            "description": "Entrada do moderador",
        }

    def _schedule_payload(self):
        return {
            "action": "create_schedule",
            "sch_create-name": "Comercial",
            "sch_create-expected_hours_per_day": "8",
            "sch_create-working_days_pick": ["mon", "tue"],
        }

    def test_finance_manager_creates_entry_but_nothing_else(self):
        self._login_moderator("financeiro.manage")

        response = self.client.post(
            reverse("admin-config"), self._financial_entry_payload()
        )
        self.assertEqual(
            response["Location"], reverse("admin-config") + "#admin-config-ws-caixa"
        )
        entry = FinancialEntry.objects.get()
        self.assertEqual(entry.workspace, self.ws)
        self.assertEqual(entry.created_by, self.moderator)

        response = self.client.post(
            reverse("admin-config-member-remove-membership"),
            {"user_id": self.member.pk},
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json(), {"ok": False, "error": ACTION_DENIED_MESSAGE})
        self.assertTrue(
            Membership.objects.filter(user=self.member, workspace=self.ws).exists()
        )

        # Sem Estrutura nem Equipe a página de departamentos nem abre.
        response = self.client.post(reverse("admin-home"), self._schedule_payload())
        self.assertRedirects(
            response, reverse("admin-config"), fetch_redirect_response=False
        )
        self.assertFalse(WorkSchedule.objects.exists())

        response = self.client.post(
            reverse("admin-config"),
            {
                "action": "create_client",
                "cli_create-name": "Negado",
                "cli_create-is_active": "on",
            },
            follow=True,
        )
        self.assertContains(response, ACTION_DENIED_MESSAGE)
        self.assertFalse(Client.objects.exists())

    def test_view_level_cannot_post(self):
        self._login_moderator("financeiro.view", "cadastros.view", "estrutura.view")

        response = self.client.post(
            reverse("admin-config"), self._financial_entry_payload()
        )
        self.assertRedirects(
            response, reverse("admin-config"), fetch_redirect_response=False
        )
        self.assertFalse(FinancialEntry.objects.exists())

        client = Client.objects.create(workspace=self.ws, name="Cliente fixo")
        for payload in (
            {
                "action": "create_client",
                "cli_create-name": "Negado",
                "cli_create-is_active": "on",
            },
            {
                "action": "update_client",
                "client_id": client.pk,
                "cli_edit-name": "Trocado",
            },
            {"action": "delete_client", "client_id": client.pk},
        ):
            with self.subTest(action=payload["action"]):
                response = self.client.post(reverse("admin-config"), payload)
                self.assertRedirects(
                    response, reverse("admin-config"), fetch_redirect_response=False
                )
        self.assertEqual(
            list(Client.objects.values_list("name", flat=True)), ["Cliente fixo"]
        )

        response = self.client.post(reverse("admin-home"), self._schedule_payload())
        self.assertRedirects(
            response, reverse("admin-home"), fetch_redirect_response=False
        )
        self.assertFalse(WorkSchedule.objects.exists())

    def test_structure_manager_creates_schedule(self):
        self._login_moderator("estrutura.manage")
        response = self.client.post(reverse("admin-home"), self._schedule_payload())
        self.assertEqual(
            response["Location"], reverse("admin-home") + "#admin-tt-expedientes"
        )
        self.assertEqual(WorkSchedule.objects.get().workspace, self.ws)

    def test_owner_only_actions_are_denied_even_with_every_sector(self):
        self._login_moderator(*ALL_PERMISSIONS)
        for payload in (
            {
                "action": "update_member_access",
                "user_id": self.member.pk,
                "role": Membership.ROLE_MODERATOR,
                "permissions": ["financeiro.manage"],
            },
            {
                "action": "update_member_access",
                "user_id": self.moderator.pk,
                "role": Membership.ROLE_MODERATOR,
                "permissions": list(ALL_PERMISSIONS),
            },
            {"action": "remove_workspace_avatar"},
            {"action": "acao_inexistente"},
        ):
            with self.subTest(payload=payload):
                response = self.client.post(
                    reverse("admin-config"), payload, follow=True
                )
                self.assertContains(response, ACTION_DENIED_MESSAGE)
        self.member_membership.refresh_from_db()
        self.assertEqual(self.member_membership.role, Membership.ROLE_USER)
        self.assertEqual(self.member_membership.permissions, [])


class ModeratorEscalationTests(WorkspaceAccessTestBase):
    """O moderador não mexe no dono, em outros moderadores nem nos próprios dados."""

    def setUp(self):
        super().setUp()
        self._login_moderator("equipe.manage", "remuneracao.manage")

    def test_remove_membership_only_for_regular_members(self):
        url = reverse("admin-config-member-remove-membership")
        self.assertEqual(
            self.client.post(url, {"user_id": self.owner.pk}).status_code, 400
        )
        for protected in (self.other_moderator, self.moderator):
            with self.subTest(target=protected.email):
                response = self.client.post(url, {"user_id": protected.pk})
                self.assertEqual(response.status_code, 403)
                self.assertTrue(
                    Membership.objects.filter(
                        user=protected, workspace=self.ws
                    ).exists()
                )

        response = self.client.post(url, {"user_id": self.member.pk})
        self.assertEqual(response.json(), {"ok": True})
        self.assertFalse(
            Membership.objects.filter(user=self.member, workspace=self.ws).exists()
        )

    def test_client_links_only_for_regular_members(self):
        client = Client.objects.create(workspace=self.ws, name="Cliente vínculo")
        url = reverse("admin-config-member-link-client")
        for protected in (self.other_moderator, self.moderator, self.owner):
            with self.subTest(target=protected.email):
                response = self.client.post(
                    url, {"user_id": protected.pk, "client_id": client.pk}
                )
                self.assertEqual(response.status_code, 403)
        self.assertFalse(UserClient.objects.exists())

        response = self.client.post(
            url, {"user_id": self.member.pk, "client_id": client.pk}
        )
        self.assertEqual(response.status_code, 200)
        link = UserClient.objects.get()
        self.assertEqual(link.user, self.member)

        # Vínculo de outro moderador não pode ser desfeito.
        protected_link = UserClient.objects.create(
            user=self.other_moderator, workspace=self.ws, client=client
        )
        response = self.client.post(
            reverse("admin-config-member-unlink-client"), {"uc_id": protected_link.pk}
        )
        self.assertEqual(response.status_code, 403)
        self.assertTrue(UserClient.objects.filter(pk=protected_link.pk).exists())

    def test_cannot_create_own_compensation(self):
        own_profile = self._profile(self.moderator)
        member_profile = self._profile(self.member)

        def payload(profile):
            return {
                "action": "create_compensation_history",
                "ch_create-employee_profile": profile.pk,
                "ch_create-compensation_type": "hourly",
                "ch_create-monthly_salary": "",
                "ch_create-hourly_rate": "999.00",
                "ch_create-estimated_monthly_hours": "",
                "ch_create-start_date": "2026-01-01",
                "ch_create-end_date": "",
            }

        response = self.client.post(reverse("admin-config"), payload(own_profile))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(CompensationHistory.objects.exists())

        response = self.client.post(reverse("admin-config"), payload(member_profile))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            CompensationHistory.objects.get().employee_profile, member_profile
        )

    def test_cannot_change_or_delete_protected_compensation(self):
        for protected in (self.moderator, self.other_moderator, self.owner):
            with self.subTest(target=protected.email):
                ch = self._compensation(self._profile(protected))
                response = self.client.post(
                    reverse("admin-config"),
                    {
                        "action": "update_compensation_history",
                        "compensation_history_id": ch.pk,
                        "ch_edit-employee_profile": ch.employee_profile_id,
                        "ch_edit-compensation_type": "hourly",
                        "ch_edit-hourly_rate": "999.00",
                        "ch_edit-start_date": "2026-01-01",
                    },
                    follow=True,
                )
                self.assertContains(
                    response, "Sem permissão para alterar esta remuneração."
                )
                ch.refresh_from_db()
                self.assertEqual(ch.hourly_rate, Decimal("50.00"))

                response = self.client.post(
                    reverse("admin-config"),
                    {
                        "action": "delete_compensation_history",
                        "compensation_history_id": ch.pk,
                    },
                    follow=True,
                )
                self.assertContains(
                    response, "Sem permissão para excluir esta remuneração."
                )
                self.assertTrue(CompensationHistory.objects.filter(pk=ch.pk).exists())

    def test_cannot_change_own_employee_profile(self):
        own_profile = self._profile(self.moderator)
        response = self.client.post(
            reverse("admin-config"),
            {
                "action": "delete_employee_profile",
                "employee_profile_id": own_profile.pk,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(EmployeeProfile.objects.filter(pk=own_profile.pk).exists())

    def test_protected_rows_render_without_controls(self):
        self._compensation(self._profile(self.other_moderator))
        member_ch = self._compensation(self._profile(self.member))
        response = self.client.get(reverse("admin-config"))
        self.assertContains(response, "data-admin-config-ch-edit", count=1)
        self.assertContains(response, f'data-ch-id="{member_ch.pk}"')
        # Na aba Membros só a linha do membro comum tem o botão de remover.
        self.assertContains(response, "acf-members__row-remove", count=1)
        self.assertNotContains(response, "data-acf-access-edit")


class ModeratorMembersAddTests(WorkspaceAccessTestBase):
    """Adicionar membro: o moderador fica restrito ao workspace ativo."""

    def setUp(self):
        super().setUp()
        self.other_ws = Workspace.objects.create(
            owner=self.owner, workspace_name="WSReservado"
        )

    def _payload(self, **overrides):
        data = {
            "workspace": self.ws.pk,
            "first_name": "Nova",
            "email": "nova.access@example.com",
            "password": "SenhaForte!234",
            "password_confirm": "SenhaForte!234",
        }
        data.update(overrides)
        return data

    def test_form_offers_only_the_active_workspace(self):
        self._login_moderator("equipe.manage")
        response = self.client.get(reverse("admin-members-add"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "WSAccess")
        self.assertNotContains(response, "WSReservado")
        self.assertContains(response, "Voltar aos membros")

    def test_cannot_add_member_to_another_workspace(self):
        self._login_moderator("equipe.manage")
        response = self.client.post(
            reverse("admin-members-add"), self._payload(workspace=self.other_ws.pk)
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(email="nova.access@example.com").exists())
        self.assertFalse(Membership.objects.filter(workspace=self.other_ws).exists())

    def test_adds_regular_member_to_active_workspace(self):
        self._login_moderator("equipe.manage")
        response = self.client.post(reverse("admin-members-add"), self._payload())
        self.assertEqual(response.status_code, 302)
        membership = Membership.objects.get(user__email="nova.access@example.com")
        self.assertEqual(membership.workspace, self.ws)
        self.assertEqual(membership.role, Membership.ROLE_USER)
        self.assertEqual(membership.permissions, [])

    def test_existing_account_is_not_renamed_by_moderator(self):
        existing = User.objects.create_user(
            email="existente.access@example.com", password="x", first_name="Original"
        )
        self._login_moderator("equipe.manage")
        self.client.post(
            reverse("admin-members-add"),
            self._payload(email=existing.email, first_name="Renomeado"),
        )
        existing.refresh_from_db()
        self.assertEqual(existing.first_name, "Original")

    def test_view_level_cannot_open_the_form(self):
        self._login_moderator("equipe.view")
        response = self.client.get(reverse("admin-members-add"))
        self.assertRedirects(
            response, reverse("admin-home"), fetch_redirect_response=False
        )
        response = self.client.post(reverse("admin-members-add"), self._payload())
        self.assertFalse(User.objects.filter(email="nova.access@example.com").exists())
