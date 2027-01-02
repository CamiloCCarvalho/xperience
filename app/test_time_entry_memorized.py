import json
from datetime import time
from decimal import Decimal

from django.test import Client, TestCase
from django.urls import reverse

from app.models import Client as AppClient
from app.models import (
    Department,
    Membership,
    MemorizedTimeEntry,
    Project,
    TimeEntryTemplate,
    User,
    UserClient,
    UserDepartment,
    UserProject,
    Workspace,
)
from app.time_entry_memorized import MEMORIZED_ENTRY_LIMIT
from app.workspace_session import SESSION_MEMBER_WORKSPACE_KEY


class MemorizedTimeEntryApiTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            email="owner.memo@example.com",
            password="x",
            first_name="Owner",
            platform_role=User.PlatformRole.ADMIN,
        )
        self.member = User.objects.create_user(
            email="member.memo@example.com",
            password="x",
            first_name="Member",
        )
        self.other = User.objects.create_user(
            email="other.memo@example.com",
            password="x",
            first_name="Other",
        )
        self.ws = Workspace.objects.create(owner=self.owner, workspace_name="WSMemo")
        Membership.objects.create(user=self.member, workspace=self.ws, role="user")
        Membership.objects.create(user=self.other, workspace=self.ws, role="user")
        self.dept = Department.objects.create(workspace=self.ws, name="DeptMemo")
        self.tpl = TimeEntryTemplate.objects.create(
            workspace=self.ws,
            name="TplMemo",
            use_client=True,
            use_project=True,
            use_task=False,
            use_type=True,
            use_description=True,
        )
        self.dept.template = self.tpl
        self.dept.save(update_fields=["template"])
        UserDepartment.objects.create(
            user=self.member,
            workspace=self.ws,
            department=self.dept,
            is_primary=True,
        )
        UserDepartment.objects.create(
            user=self.other,
            workspace=self.ws,
            department=self.dept,
            is_primary=True,
        )
        self.cli = AppClient.objects.create(workspace=self.ws, name="Cliente Memo")
        self.other_cli = AppClient.objects.create(
            workspace=self.ws, name="Cliente Sem Acesso"
        )
        UserClient.objects.create(user=self.member, workspace=self.ws, client=self.cli)
        self.proj = Project.objects.create(
            workspace=self.ws,
            client=self.cli,
            name="Projeto Memo",
        )
        UserProject.objects.create(
            user=self.member, workspace=self.ws, project=self.proj
        )
        self.client = Client()
        self._login_member(self.member)

    def _login_member(self, user):
        self.client.force_login(user)
        session = self.client.session
        session[SESSION_MEMBER_WORKSPACE_KEY] = self.ws.pk
        session.save()

    def _payload(self, **overrides):
        data = {
            "workspace_id": self.ws.pk,
            "entry_mode": "duration",
            "hours": "2.50",
            "client_id": self.cli.pk,
            "project_id": self.proj.pk,
            "task_id": "",
            "entry_type": "internal",
            "description": "Reunião semanal",
            "is_overtime": False,
        }
        data.update(overrides)
        return data

    def _post_json(self, url, data):
        return self.client.post(
            url, data=json.dumps(data), content_type="application/json"
        )

    def test_create_memorized_entry(self):
        response = self._post_json(
            reverse("user-time-entry-memorized-create"),
            self._payload(),
        )
        self.assertEqual(response.status_code, 201, response.content)
        body = response.json()
        self.assertTrue(body["ok"])
        self.assertTrue(body["created"])
        self.assertEqual(MemorizedTimeEntry.objects.count(), 1)
        entry = MemorizedTimeEntry.objects.get()
        self.assertEqual(entry.user, self.member)
        self.assertEqual(entry.hours, Decimal("2.50"))
        self.assertEqual(entry.client, self.cli)
        self.assertEqual(body["entry"]["client_name"], "Cliente Memo")
        self.assertEqual(len(body["entries"]), 1)

    def test_duplicate_returns_existing(self):
        url = reverse("user-time-entry-memorized-create")
        first = self._post_json(url, self._payload())
        second = self._post_json(url, self._payload())
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertFalse(second.json()["created"])
        self.assertEqual(second.json()["entry"]["id"], first.json()["entry"]["id"])
        self.assertEqual(MemorizedTimeEntry.objects.count(), 1)

    def test_limit_is_enforced(self):
        url = reverse("user-time-entry-memorized-create")
        for index in range(MEMORIZED_ENTRY_LIMIT):
            response = self._post_json(url, self._payload(hours=f"{index + 1}.00"))
            self.assertEqual(response.status_code, 201, response.content)
        blocked = self._post_json(url, self._payload(hours="20.00"))
        self.assertEqual(blocked.status_code, 400)
        self.assertIn("limite", blocked.json()["error"])
        self.assertEqual(MemorizedTimeEntry.objects.count(), MEMORIZED_ENTRY_LIMIT)

    def test_client_without_access_is_rejected(self):
        response = self._post_json(
            reverse("user-time-entry-memorized-create"),
            self._payload(client_id=self.other_cli.pk),
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("acesso", response.json()["error"])
        self.assertEqual(MemorizedTimeEntry.objects.count(), 0)

    def test_delete_other_user_entry_returns_404(self):
        foreign = MemorizedTimeEntry.objects.create(
            user=self.other,
            workspace=self.ws,
            entry_mode=MemorizedTimeEntry.EntryMode.DURATION,
            hours=Decimal("1.00"),
            client=self.cli,
            project=self.proj,
            entry_type="internal",
            description="De outro membro",
        )
        response = self.client.post(
            reverse("user-time-entry-memorized-delete", kwargs={"pk": foreign.pk})
        )
        self.assertEqual(response.status_code, 404)
        self.assertTrue(MemorizedTimeEntry.objects.filter(pk=foreign.pk).exists())

    def test_delete_own_entry(self):
        created = self._post_json(
            reverse("user-time-entry-memorized-create"),
            self._payload(),
        )
        pk = created.json()["entry"]["id"]
        response = self.client.post(
            reverse("user-time-entry-memorized-delete", kwargs={"pk": pk})
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["entries"], [])
        self.assertFalse(MemorizedTimeEntry.objects.filter(pk=pk).exists())

    def test_create_requires_login_and_member(self):
        url = reverse("user-time-entry-memorized-create")
        self.client.logout()
        anonymous = self._post_json(url, self._payload())
        self.assertEqual(anonymous.status_code, 302)

        self.client.force_login(self.owner)
        admin = self._post_json(url, self._payload())
        self.assertEqual(admin.status_code, 302)
        self.assertEqual(admin["Location"], reverse("admin-workspaces"))

    def test_time_range_entry_is_stored(self):
        response = self._post_json(
            reverse("user-time-entry-memorized-create"),
            self._payload(
                entry_mode="time_range",
                hours="",
                start_time="09:00",
                end_time="11:30",
            ),
        )
        self.assertEqual(response.status_code, 201, response.content)
        entry = MemorizedTimeEntry.objects.get()
        self.assertEqual(entry.start_time, time(9, 0))
        self.assertEqual(entry.end_time, time(11, 30))
        self.assertIsNone(entry.hours)

    def test_home_lists_memorized_entries(self):
        MemorizedTimeEntry.objects.create(
            user=self.member,
            workspace=self.ws,
            entry_mode=MemorizedTimeEntry.EntryMode.DURATION,
            hours=Decimal("3.00"),
            client=self.cli,
            project=self.proj,
            entry_type="internal",
            description="Checklist",
        )
        response = self.client.get(reverse("user-home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Apontamentos Memorizados")
        self.assertNotContains(response, "Apotamentos Memorizados")
        self.assertContains(response, "q1-memorized-entries-data")
        self.assertContains(response, "Checklist")
        self.assertEqual(len(response.context["memorized_entries"]), 1)
        self.assertContains(response, 'id="q1-btn-memorize"')
        self.assertContains(response, 'aria-expanded="true"')
        self.assertContains(response, 'id="q4-history-content"')
