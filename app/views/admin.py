from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import cast

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from app.admin_dashboard_data import (
    build_admin_dashboard,
    restrict_dashboard_for_access,
)
from app.avatar import (
    handle_user_avatar_upload,
    handle_workspace_avatar_upload,
    remove_user_avatar,
    remove_workspace_avatar,
    user_avatar_url,
    workspace_avatar_url,
)
from app.decorators import (
    admin_active_workspace_required,
    platform_admin_required,
    require_workspace_permission,
    workspace_management_required,
)
from app.financial import calculate_workspace_balance
from app.forms import (
    BudgetGoalForm,
    ClientCreateForm,
    CompensationHistoryForm,
    DepartmentForm,
    EmployeeProfileForm,
    FinancialEntryManualForm,
    JobHistoryForm,
    JobRoleForm,
    MemberAddForm,
    ProjectCreateForm,
    TaskCreateForm,
    TimeEntryTemplateForm,
    UserBirthDateForm,
    UserDepartmentAssignForm,
    WorkScheduleForm,
    WorkspaceCreateForm,
)
from app.models import (
    BudgetGoal,
    Client,
    CompensationHistory,
    Department,
    EmployeeProfile,
    FinancialEntry,
    JobHistory,
    JobRole,
    Membership,
    Project,
    Task,
    TimeEntryTemplate,
    User,
    UserClient,
    UserDepartment,
    UserProject,
    WorkSchedule,
    Workspace,
)
from app.mural_board_service import load_mural_payload
from app.mural_palette import mural_palette_for_ui
from app.workspace_access import (
    ACTION_DENIED_MESSAGE,
    ADMIN_CONFIG_ACTION_PERMISSIONS,
    ADMIN_HOME_ACTION_PERMISSIONS,
    PROTECTED_MEMBER_MESSAGE,
    SECTORS,
    WorkspaceAccess,
    owner_access,
    set_member_access,
    stored_permissions,
)
from app.workspace_session import (
    attach_admin_workspace_to_request,
    clear_admin_workspace,
    get_admin_workspace_id,
    set_admin_workspace,
)

page_admin = "xperience/pages/admin/"


def _format_brl_money(value: Decimal | int | float | None) -> str:
    amount = Decimal(str(value if value is not None else 0))
    quantized = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    s = f"{quantized:,.2f}"
    return "R$ " + s.replace(",", "X").replace(".", ",").replace("X", ".")


def _admin_context(request):
    user = request.user
    assert isinstance(user, User)
    access = getattr(request, "workspace_access", None)
    if access is None:
        # Telas só do dono (workspaces, mural, conta): o workspace vem da sessão da gestão.
        attach_admin_workspace_to_request(request, user)
        access = owner_access(user, request.active_admin_workspace)
    return {
        "user_avatar_url": user_avatar_url(user),
        "active_admin_workspace": request.active_admin_workspace,
        "workspace_access": access,
    }


def _only_if(allowed: bool, queryset):
    """Devolve o queryset só para quem pode ver a aba; senão, vazio (o dado não vai ao template)."""
    return queryset if allowed else queryset.none()


@platform_admin_required
def admin_workspaces(request):
    user = request.user
    assert isinstance(user, User)
    workspaces = list(Workspace.objects.filter(owner=user))
    for w in workspaces:
        w.display_avatar_url = workspace_avatar_url(w)

    if request.method == "POST":
        action = (request.POST.get("action") or "").strip()

        if action == "delete_workspace":
            try:
                del_id = int(request.POST.get("workspace_id", ""))
            except (TypeError, ValueError):
                del_id = 0
            to_delete = Workspace.objects.filter(pk=del_id, owner=user).first()
            if to_delete is None:
                messages.error(
                    request,
                    "Não foi possível excluir: workspace inválido ou não pertence à sua conta.",
                )
            else:
                name = to_delete.workspace_name
                if get_admin_workspace_id(request) == to_delete.pk:
                    clear_admin_workspace(request)
                to_delete.delete()
                messages.success(
                    request,
                    f"Workspace «{name}» excluído. Membros, clientes, projetos e apontamentos "
                    "deste workspace foram removidos; contas de usuário em outros workspaces "
                    "permanecem intactas.",
                )
            return redirect("admin-workspaces")

        try:
            ws_id = int(request.POST.get("workspace_id", ""))
        except (TypeError, ValueError):
            ws_id = 0
        chosen = Workspace.objects.filter(pk=ws_id, owner=user).first()
        if chosen is not None:
            set_admin_workspace(request, chosen.pk)
            messages.success(
                request,
                f"Workspace ativo na gestão: «{chosen.workspace_name}».",
            )
            return redirect("admin-home")
        messages.error(request, "Workspace inválido ou não pertence à sua conta.")

    ctx = _admin_context(request)
    ctx["workspaces"] = workspaces
    ctx["workspace_count"] = len(workspaces)
    return render(request, page_admin + "workspaces.html", context=ctx)


def _admin_home_redirect_hash(fragment: str) -> HttpResponseRedirect:
    """Redirect para a home admin mantendo a aba (ex.: ``#admin-tt-expedientes``)."""
    return HttpResponseRedirect(f"{reverse('admin-home')}{fragment}")


def _admin_home_member_rows(ws: Workspace):
    uds_by_user: dict[int, list[UserDepartment]] = {}
    for ud in (
        UserDepartment.objects.filter(workspace=ws)
        .select_related("department")
        .order_by("-is_primary", "department__name")
    ):
        uds_by_user.setdefault(ud.user_id, []).append(ud)
    rows = []
    for m in (
        Membership.objects.filter(workspace=ws)
        .select_related("user")
        .order_by("user__email")
    ):
        user_departments = uds_by_user.get(m.user_id, [])
        rows.append(
            {
                "user": m.user,
                "department_links": user_departments,
                "department": (
                    user_departments[0].department if user_departments else None
                ),
            }
        )
    return rows


@workspace_management_required
@require_workspace_permission("estrutura.view", "equipe.view")
def admin_home(request):
    ws = getattr(request, "active_admin_workspace", None)
    access: WorkspaceAccess = request.workspace_access
    ctx = _admin_context(request)
    if ws is None:
        return render(request, page_admin + "home.html", context=ctx)

    template_form = TimeEntryTemplateForm(prefix="tpl_create", workspace=ws)
    template_edit_form = TimeEntryTemplateForm(prefix="tpl_edit", workspace=ws)
    schedule_form = WorkScheduleForm(prefix="sch_create", workspace=ws)
    schedule_edit_form = WorkScheduleForm(prefix="sch_edit", workspace=ws)
    schedule_edit_dialog_open = False
    schedule_edit_target_id = ""
    schedule_create_dialog_open = False
    department_form = DepartmentForm(prefix="dept_create", workspace=ws)
    department_edit_form = DepartmentForm(prefix="dept_edit", workspace=ws)
    department_edit_dialog_open = False
    department_edit_target_id = ""
    department_create_dialog_open = False
    user_department_assign_form = UserDepartmentAssignForm(
        prefix="ud_assign", workspace=ws
    )
    member_assign_dialog_open = False
    member_assign_target_user_id = ""
    member_assign_target_user_email = ""
    template_edit_dialog_open = False
    template_edit_target_id = ""
    template_create_dialog_open = False

    if request.method == "POST":
        action = request.POST.get("action")
        if not access.allows_action(ADMIN_HOME_ACTION_PERMISSIONS, action):
            messages.error(request, ACTION_DENIED_MESSAGE)
            return redirect("admin-home")
        if action == "create_template":
            template_form = TimeEntryTemplateForm(
                request.POST, prefix="tpl_create", workspace=ws
            )
            if template_form.is_valid():
                template_form.save()
                messages.success(request, "Template criado.")
                return redirect("admin-home")
            template_create_dialog_open = True
        elif action == "update_template":
            template = TimeEntryTemplate.objects.filter(
                pk=request.POST.get("template_id"),
                workspace=ws,
            ).first()
            if template is None:
                messages.error(request, "Template inválido.")
                return redirect("admin-home")
            template_edit_form = TimeEntryTemplateForm(
                request.POST, prefix="tpl_edit", workspace=ws, instance=template
            )
            if template_edit_form.is_valid():
                template_edit_form.save()
                messages.success(request, "Template atualizado.")
                return redirect("admin-home")
            template_form = TimeEntryTemplateForm(prefix="tpl_create", workspace=ws)
            template_edit_dialog_open = True
            template_edit_target_id = str(request.POST.get("template_id") or "")
        elif action == "delete_template":
            deleted, _ = TimeEntryTemplate.objects.filter(
                pk=request.POST.get("template_id"),
                workspace=ws,
            ).delete()
            (
                messages.success(request, "Template removido.")
                if deleted
                else messages.error(request, "Template não encontrado.")
            )
            return redirect("admin-home")
        elif action == "create_schedule":
            schedule_form = WorkScheduleForm(
                request.POST, prefix="sch_create", workspace=ws
            )
            if schedule_form.is_valid():
                schedule_form.save()
                messages.success(request, "Expediente criado.")
                return _admin_home_redirect_hash("#admin-tt-expedientes")
            schedule_create_dialog_open = True
        elif action == "update_schedule":
            schedule = WorkSchedule.objects.filter(
                pk=request.POST.get("schedule_id"),
                workspace=ws,
            ).first()
            if schedule is None:
                messages.error(request, "Expediente inválido.")
                return _admin_home_redirect_hash("#admin-tt-expedientes")
            schedule_edit_form = WorkScheduleForm(
                request.POST, prefix="sch_edit", workspace=ws, instance=schedule
            )
            if schedule_edit_form.is_valid():
                schedule_edit_form.save()
                messages.success(request, "Expediente atualizado.")
                return _admin_home_redirect_hash("#admin-tt-expedientes")
            schedule_form = WorkScheduleForm(prefix="sch_create", workspace=ws)
            schedule_edit_dialog_open = True
            schedule_edit_target_id = str(request.POST.get("schedule_id") or "")
        elif action == "delete_schedule":
            deleted, _ = WorkSchedule.objects.filter(
                pk=request.POST.get("schedule_id"),
                workspace=ws,
            ).delete()
            (
                messages.success(request, "Expediente removido.")
                if deleted
                else messages.error(request, "Expediente não encontrado.")
            )
            return _admin_home_redirect_hash("#admin-tt-expedientes")
        elif action == "create_department":
            department_form = DepartmentForm(
                request.POST, prefix="dept_create", workspace=ws
            )
            if department_form.is_valid():
                department_form.save()
                messages.success(request, "Departamento criado.")
                return _admin_home_redirect_hash("#admin-tt-departamentos")
            department_create_dialog_open = True
        elif action == "update_department":
            department = Department.objects.filter(
                pk=request.POST.get("department_id"),
                workspace=ws,
            ).first()
            if department is None:
                messages.error(request, "Departamento inválido.")
                return _admin_home_redirect_hash("#admin-tt-departamentos")
            department_edit_form = DepartmentForm(
                request.POST, prefix="dept_edit", workspace=ws, instance=department
            )
            if department_edit_form.is_valid():
                department_edit_form.save()
                messages.success(request, "Departamento atualizado.")
                return _admin_home_redirect_hash("#admin-tt-departamentos")
            department_form = DepartmentForm(prefix="dept_create", workspace=ws)
            department_edit_dialog_open = True
            department_edit_target_id = str(request.POST.get("department_id") or "")
        elif action == "delete_department":
            deleted, _ = Department.objects.filter(
                pk=request.POST.get("department_id"),
                workspace=ws,
            ).delete()
            (
                messages.success(request, "Departamento removido.")
                if deleted
                else messages.error(request, "Departamento não encontrado.")
            )
            return _admin_home_redirect_hash("#admin-tt-departamentos")
        elif action == "assign_user_department":
            try:
                uid = int(request.POST.get("user_id", ""))
            except (TypeError, ValueError):
                messages.error(request, "Dados inválidos.")
                return _admin_home_redirect_hash("#admin-tt-membros")
            user_obj = User.objects.filter(pk=uid).first()
            if (
                user_obj is None
                or not Membership.objects.filter(user=user_obj, workspace=ws).exists()
            ):
                messages.error(
                    request,
                    "Não foi possível atribuir: verifique usuário e departamento.",
                )
                return _admin_home_redirect_hash("#admin-tt-membros")
            if not access.can_manage_member(user_obj.pk):
                messages.error(request, PROTECTED_MEMBER_MESSAGE)
                return _admin_home_redirect_hash("#admin-tt-membros")
            user_department_assign_form = UserDepartmentAssignForm(
                request.POST,
                prefix="ud_assign",
                workspace=ws,
            )
            if not user_department_assign_form.is_valid():
                member_assign_dialog_open = True
                member_assign_target_user_id = str(uid)
                member_assign_target_user_email = user_obj.email
            else:
                user_department = user_department_assign_form.save(commit=False)
                user_department.user = user_obj
                user_department.workspace = ws
                new_start_date = user_department.start_date or date.today()
                active_links = UserDepartment.objects.filter(
                    user=user_obj,
                    workspace=ws,
                    end_date__isnull=True,
                )
                same_department_active = active_links.filter(
                    department=user_department.department
                ).first()
                if same_department_active is not None:
                    messages.info(
                        request,
                        "Este membro já está ativo neste departamento.",
                    )
                    return _admin_home_redirect_hash("#admin-tt-membros")

                try:
                    with transaction.atomic():
                        # Ao trocar de departamento, encerramos o vínculo ativo anterior.
                        for current in active_links:
                            current.end_date = new_start_date
                            if user_department.is_primary:
                                current.is_primary = False
                            current.save(update_fields=["end_date", "is_primary"])

                        if user_department.is_primary:
                            UserDepartment.objects.filter(
                                user=user_obj,
                                workspace=ws,
                                is_primary=True,
                            ).update(is_primary=False)

                        user_department.save()
                except IntegrityError:
                    messages.error(
                        request,
                        "Não foi possível salvar o vínculo. Execute as migrations "
                        "pendentes (`python manage.py migrate`) para habilitar "
                        "múltiplos departamentos por usuário.",
                    )
                else:
                    messages.success(request, "Departamento vinculado ao membro.")
                return _admin_home_redirect_hash("#admin-tt-membros")
        elif action == "delete_user_department":
            user_department = UserDepartment.objects.filter(
                pk=request.POST.get("user_department_id"),
                workspace=ws,
            ).first()
            if user_department is None:
                messages.error(request, "Vínculo de departamento não encontrado.")
            elif not access.can_manage_member(user_department.user_id):
                messages.error(request, PROTECTED_MEMBER_MESSAGE)
            else:
                user_department.delete()
                messages.success(request, "Vínculo de departamento removido.")
            return _admin_home_redirect_hash("#admin-tt-membros")

    departments = list(
        Department.objects.filter(workspace=ws)
        .select_related("schedule", "template")
        .order_by("name")
    )
    can_view_structure = access.can_view("estrutura")
    member_rows = _admin_home_member_rows(ws) if access.can_view("equipe") else []
    for row in member_rows:
        row["manageable"] = access.can_manage("equipe") and access.can_manage_member(
            row["user"].pk
        )
    ctx.update(
        {
            "time_templates": _only_if(
                can_view_structure,
                TimeEntryTemplate.objects.filter(workspace=ws).order_by("name"),
            ),
            "work_schedules": _only_if(
                can_view_structure,
                WorkSchedule.objects.filter(workspace=ws).order_by("name"),
            ),
            # A lista de departamentos também alimenta o vínculo de membros (setor Equipe).
            "departments": departments,
            "member_rows": member_rows,
            "template_form": template_form,
            "template_edit_form": template_edit_form,
            "template_edit_dialog_open": template_edit_dialog_open,
            "template_edit_target_id": template_edit_target_id,
            "template_create_dialog_open": template_create_dialog_open,
            "schedule_form": schedule_form,
            "schedule_edit_form": schedule_edit_form,
            "schedule_edit_dialog_open": schedule_edit_dialog_open,
            "schedule_edit_target_id": schedule_edit_target_id,
            "schedule_create_dialog_open": schedule_create_dialog_open,
            "department_form": department_form,
            "department_edit_form": department_edit_form,
            "department_edit_dialog_open": department_edit_dialog_open,
            "department_edit_target_id": department_edit_target_id,
            "department_create_dialog_open": department_create_dialog_open,
            "user_department_assign_form": user_department_assign_form,
            "member_assign_dialog_open": member_assign_dialog_open,
            "member_assign_target_user_id": member_assign_target_user_id,
            "member_assign_target_user_email": member_assign_target_user_email,
        }
    )
    return render(request, page_admin + "home.html", context=ctx)


@workspace_management_required
@require_workspace_permission("dashboard.view")
def admin_dashboard(request):
    ws = request.active_admin_workspace
    assert ws is not None
    access: WorkspaceAccess = request.workspace_access
    period_key = (request.GET.get("period") or "month_current").strip()
    ctx = _admin_context(request)
    ctx["dashboard"] = restrict_dashboard_for_access(
        build_admin_dashboard(ws, period_key),
        can_view_finance=access.can_view("financeiro"),
        can_view_team_cost=access.can_view("remuneracao"),
    )
    return render(request, page_admin + "dashboard.html", context=ctx)


@platform_admin_required
@admin_active_workspace_required
def admin_mural(request):
    ctx = _admin_context(request)
    ws = ctx.get("active_admin_workspace")
    if ws is None:
        return render(request, page_admin + "mural.html", context=ctx)
    user = request.user
    assert isinstance(user, User)
    ctx["mural"] = load_mural_payload(ws, user, include_inactive_mural_statuses=True)
    clients_meta = [
        {"id": c.pk, "name": c.name}
        for c in Client.objects.filter(workspace=ws).order_by("name")
    ]
    projects_meta = [
        {"id": p.pk, "name": p.name, "client_id": p.client_id}
        for p in Project.objects.filter(workspace=ws).order_by("name")
    ]
    tasks_meta = [
        {"id": t.pk, "name": t.name, "project_id": t.project_id}
        for t in Task.objects.filter(project__workspace=ws)
        .select_related("project")
        .order_by("name")
    ]
    departments_meta = [
        {"id": d.pk, "name": d.name}
        for d in Department.objects.filter(workspace=ws).order_by("name")
    ]
    mem_ids = Membership.objects.filter(workspace=ws).values_list("user_id", flat=True)
    mural_users = User.objects.filter(pk__in=mem_ids).order_by("email")
    members_meta = [
        {"id": u.pk, "label": ((u.get_full_name() or "").strip() or u.email)}
        for u in mural_users
    ]
    goals_meta: list[dict[str, object]] = []
    for bg in (
        BudgetGoal.public_for_workspace(workspace=ws)
        .select_related("client", "project")
        .order_by("-created_at", "-pk")
    ):
        if bg.project_id:
            scope = bg.project.name if bg.project else "Projeto"
        elif bg.client_id:
            scope = bg.client.name if bg.client else "Cliente"
        else:
            scope = "Workspace"
        goals_meta.append(
            {"id": bg.pk, "name": f"{scope} · {bg.minimum_target_date.isoformat()}"}
        )
    pid = 9_876_543_211
    sid = 9_876_543_212
    ctx["mural_ui"] = {
        "currentUserId": user.pk,
        "isAdminBoard": True,
        "colorPalette": mural_palette_for_ui(),
        "clients": clients_meta,
        "projects": projects_meta,
        "tasks": tasks_meta,
        "departments": departments_meta,
        "members": members_meta,
        "budgetGoals": goals_meta,
        "urls": {
            "muralData": reverse("admin-mural-data"),
            "membersLaneLock": reverse("admin-mural-members-lane-lock"),
            "membersLaneClear": reverse("admin-mural-members-lane-clear"),
            "columnCreate": reverse("admin-mural-column-create"),
            "columnsReorder": reverse("admin-mural-columns-reorder"),
            "columnUpdate": reverse(
                "admin-mural-column-update", kwargs={"column_id": pid}
            ).replace(str(pid), "{columnId}"),
            "columnDelete": reverse(
                "admin-mural-column-delete", kwargs={"column_id": pid}
            ).replace(str(pid), "{columnId}"),
            "cardCreate": reverse("admin-mural-card-create"),
            "cardUpdate": reverse(
                "admin-mural-card-update", kwargs={"card_id": pid}
            ).replace(str(pid), "{cardId}"),
            "cardDelete": reverse(
                "admin-mural-card-delete", kwargs={"card_id": pid}
            ).replace(str(pid), "{cardId}"),
            "cardMoveToPublic": reverse(
                "admin-mural-card-move-to-public", kwargs={"card_id": pid}
            ).replace(str(pid), "{cardId}"),
            "cardMovePrivate": reverse(
                "admin-mural-card-move-private", kwargs={"card_id": pid}
            ).replace(str(pid), "{cardId}"),
            "cardReposition": reverse(
                "admin-mural-card-reposition", kwargs={"card_id": pid}
            ).replace(str(pid), "{cardId}"),
            "cardCopyToPrivate": reverse(
                "admin-mural-card-copy-to-private", kwargs={"card_id": pid}
            ).replace(str(pid), "{cardId}"),
            "statusCreate": reverse("admin-mural-status-create"),
            "statusReorder": reverse("admin-mural-status-reorder"),
            "statusUpdate": reverse(
                "admin-mural-status-update", kwargs={"status_id": sid}
            ).replace(str(sid), "{statusId}"),
        },
    }
    return render(request, page_admin + "mural.html", context=ctx)


def _user_in_workspace_admin_context(user: User, ws: Workspace) -> bool:
    if ws.owner_id == user.pk:
        return True
    return Membership.objects.filter(user=user, workspace=ws).exists()


def _admin_config_member_rows(ws: Workspace):
    uds = {
        ud.user_id: ud
        for ud in UserDepartment.objects.filter(workspace=ws).select_related(
            "department"
        )
    }
    seen: set[int] = set()
    users_ordered: list[User] = []
    memberships_by_user: dict[int, Membership] = {}
    for m in (
        Membership.objects.filter(workspace=ws)
        .select_related("user")
        .order_by("user__email")
    ):
        u = m.user
        if u.pk in seen:
            continue
        seen.add(u.pk)
        users_ordered.append(u)
        memberships_by_user[u.pk] = m
    if ws.owner_id and ws.owner_id not in seen:
        owner = User.objects.filter(pk=ws.owner_id).first()
        if owner is not None:
            users_ordered.append(owner)
            seen.add(owner.pk)
    users_ordered.sort(key=lambda u: u.email.lower())

    rows = []
    for u in users_ordered:
        m = memberships_by_user.get(u.pk)
        ud = uds.get(u.pk)
        if u.pk == ws.owner_id:
            access_level = "owner"
        elif m is not None and m.role == Membership.ROLE_MODERATOR:
            access_level = "moderator"
        else:
            access_level = "member"
        client_links = list(
            UserClient.objects.filter(user=u, workspace=ws)
            .select_related("client")
            .order_by("client__name")
        )
        project_links = list(
            UserProject.objects.filter(user=u, workspace=ws)
            .select_related("project", "project__client")
            .order_by("project__name")
        )
        rows.append(
            {
                "membership": m,
                "user": u,
                "department": ud.department if ud else None,
                "client_links": client_links,
                "project_links": project_links,
                "access_level": access_level,
                "access_permissions": (
                    sorted(stored_permissions(m)) if m is not None else []
                ),
            }
        )
    return rows


def _can_view_compensation(access: WorkspaceAccess) -> bool:
    """Salários: dono do workspace ou moderador com o setor Remuneração."""
    return access.can_view("remuneracao")


def _member_target_denied(
    access: WorkspaceAccess, target_user_id: int | None
) -> JsonResponse | None:
    """403 quando um moderador tenta mexer no dono, em outro moderador ou em si mesmo."""
    if access.can_manage_member(target_user_id):
        return None
    return JsonResponse({"ok": False, "error": PROTECTED_MEMBER_MESSAGE}, status=403)


def _annotate_compensation_display(items: list[CompensationHistory]) -> None:
    """Textos da lista de remuneração: valor principal e estimativa derivada das horas do mês."""
    for ch in items:
        if ch.compensation_type == CompensationHistory.CompensationType.MONTHLY:
            ch.display_main_value = (
                f"Salário base {_format_brl_money(ch.monthly_salary)}"
            )
            rate = ch.estimated_hourly_rate
            ch.display_estimate = (
                f"≈ {_format_brl_money(rate)} por hora" if rate is not None else ""
            )
        else:
            ch.display_main_value = f"{_format_brl_money(ch.hourly_rate)} por hora"
            total = ch.estimated_monthly_total
            ch.display_estimate = (
                f"≈ {_format_brl_money(total)} por mês" if total is not None else ""
            )


def _admin_config_redirect_hash(fragment: str) -> HttpResponseRedirect:
    """Redirect para a config do workspace com fragmento de aba (ex.: sub-aba Fornecedores)."""
    return HttpResponseRedirect(f"{reverse('admin-config')}{fragment}")


def _upcoming_birthdays(ws: Workspace, days_ahead: int = 60):
    today = date.today()
    users = User.objects.filter(
        memberships__workspace=ws,
        birth_date__isnull=False,
    ).distinct()
    rows: list[dict[str, object]] = []
    for u in users:
        assert u.birth_date is not None
        try:
            next_bday = u.birth_date.replace(year=today.year)
        except ValueError:
            # Ajuste para 29/02 em ano não bissexto.
            next_bday = date(today.year, 3, 1)
        if next_bday < today:
            try:
                next_bday = next_bday.replace(year=today.year + 1)
            except ValueError:
                next_bday = date(today.year + 1, 3, 1)
        delta = (next_bday - today).days
        if delta <= days_ahead:
            rows.append(
                {
                    "user": u,
                    "birth_date": u.birth_date,
                    "next_birthday": next_bday,
                    "days_until": delta,
                }
            )
    rows.sort(key=lambda item: cast(int, item["days_until"]))
    return rows


@workspace_management_required
@require_workspace_permission("equipe.manage", api=True)
@require_POST
def admin_config_member_link_client(request):
    ws = getattr(request, "active_admin_workspace", None)
    if ws is None:
        return JsonResponse({"ok": False, "error": "Workspace inválido."}, status=400)
    try:
        uid = int(request.POST.get("user_id", ""))
        cid = int(request.POST.get("client_id", ""))
    except (TypeError, ValueError):
        return JsonResponse({"ok": False, "error": "Dados inválidos."}, status=400)
    denied = _member_target_denied(request.workspace_access, uid)
    if denied is not None:
        return denied
    user_obj = User.objects.filter(pk=uid).first()
    client_obj = Client.objects.filter(pk=cid, workspace=ws, is_active=True).first()
    if (
        user_obj is None
        or client_obj is None
        or not _user_in_workspace_admin_context(user_obj, ws)
    ):
        return JsonResponse(
            {"ok": False, "error": "Não foi possível vincular."}, status=400
        )
    uc, _ = UserClient.objects.get_or_create(
        user=user_obj, client=client_obj, workspace=ws
    )
    return JsonResponse(
        {
            "ok": True,
            "uc_id": uc.pk,
            "client_id": client_obj.pk,
            "label": client_obj.name,
        }
    )


@workspace_management_required
@require_workspace_permission("equipe.manage", api=True)
@require_POST
def admin_config_member_unlink_client(request):
    ws = getattr(request, "active_admin_workspace", None)
    if ws is None:
        return JsonResponse({"ok": False, "error": "Workspace inválido."}, status=400)
    try:
        ucid = int(request.POST.get("uc_id", ""))
    except (TypeError, ValueError):
        return JsonResponse({"ok": False, "error": "Vínculo inválido."}, status=400)
    link = UserClient.objects.filter(pk=ucid, workspace=ws).first()
    if link is None:
        return JsonResponse(
            {"ok": False, "error": "Vínculo não encontrado."}, status=404
        )
    denied = _member_target_denied(request.workspace_access, link.user_id)
    if denied is not None:
        return denied
    link.delete()
    return JsonResponse({"ok": True})


@workspace_management_required
@require_workspace_permission("equipe.manage", api=True)
@require_POST
def admin_config_member_link_project(request):
    ws = getattr(request, "active_admin_workspace", None)
    if ws is None:
        return JsonResponse({"ok": False, "error": "Workspace inválido."}, status=400)
    try:
        uid = int(request.POST.get("user_id", ""))
        pid = int(request.POST.get("project_id", ""))
    except (TypeError, ValueError):
        return JsonResponse({"ok": False, "error": "Dados inválidos."}, status=400)
    denied = _member_target_denied(request.workspace_access, uid)
    if denied is not None:
        return denied
    user_obj = User.objects.filter(pk=uid).first()
    project_obj = Project.objects.filter(pk=pid, workspace=ws, is_active=True).first()
    if (
        user_obj is None
        or project_obj is None
        or not _user_in_workspace_admin_context(user_obj, ws)
    ):
        return JsonResponse(
            {"ok": False, "error": "Não foi possível vincular."}, status=400
        )
    up, _ = UserProject.objects.get_or_create(
        user=user_obj, project=project_obj, workspace=ws
    )
    label = f"{project_obj.client.name} — {project_obj.name}"
    return JsonResponse(
        {
            "ok": True,
            "up_id": up.pk,
            "project_id": project_obj.pk,
            "label": label,
        }
    )


@workspace_management_required
@require_workspace_permission("equipe.manage", api=True)
@require_POST
def admin_config_member_unlink_project(request):
    ws = getattr(request, "active_admin_workspace", None)
    if ws is None:
        return JsonResponse({"ok": False, "error": "Workspace inválido."}, status=400)
    try:
        upid = int(request.POST.get("up_id", ""))
    except (TypeError, ValueError):
        return JsonResponse({"ok": False, "error": "Vínculo inválido."}, status=400)
    link = UserProject.objects.filter(pk=upid, workspace=ws).first()
    if link is None:
        return JsonResponse(
            {"ok": False, "error": "Vínculo não encontrado."}, status=404
        )
    denied = _member_target_denied(request.workspace_access, link.user_id)
    if denied is not None:
        return denied
    link.delete()
    return JsonResponse({"ok": True})


@workspace_management_required
@require_workspace_permission("equipe.manage", api=True)
@require_POST
def admin_config_member_remove_membership(request):
    ws = getattr(request, "active_admin_workspace", None)
    if ws is None:
        return JsonResponse({"ok": False, "error": "Workspace inválido."}, status=400)
    try:
        uid = int(request.POST.get("user_id", ""))
    except (TypeError, ValueError):
        return JsonResponse({"ok": False, "error": "Usuário inválido."}, status=400)
    if ws.owner_id == uid:
        return JsonResponse(
            {"ok": False, "error": "Não é possível remover o dono do workspace."},
            status=400,
        )
    denied = _member_target_denied(request.workspace_access, uid)
    if denied is not None:
        return denied
    UserClient.objects.filter(user_id=uid, workspace=ws).delete()
    UserProject.objects.filter(user_id=uid, workspace=ws).delete()
    deleted, _ = Membership.objects.filter(user_id=uid, workspace=ws).delete()
    if not deleted:
        return JsonResponse(
            {"ok": False, "error": "Membro não encontrado."}, status=404
        )
    return JsonResponse({"ok": True})


@workspace_management_required
@require_workspace_permission(
    "financeiro.view",
    "cadastros.view",
    "equipe.view",
    "remuneracao.view",
)
def admin_config(request):
    ws = getattr(request, "active_admin_workspace", None)
    access: WorkspaceAccess = request.workspace_access
    ctx = _admin_context(request)
    if ws is None:
        return render(request, page_admin + "configuration.html", context=ctx)

    # Formulários de pessoas: o moderador não escolhe o dono, outro moderador nem a si mesmo.
    people_form_kwargs = {
        "workspace": ws,
        "exclude_user_ids": access.protected_user_ids,
    }

    client_form = ClientCreateForm(prefix="cli_create")
    client_edit_form = ClientCreateForm(prefix="cli_edit")
    project_form = ProjectCreateForm(prefix="prj_create", workspace=ws)
    project_edit_form = ProjectCreateForm(prefix="prj_edit", workspace=ws)
    task_form = TaskCreateForm(prefix="tsk_create", workspace=ws)
    task_edit_form = TaskCreateForm(prefix="tsk_edit", workspace=ws)
    client_create_dialog_open = False
    client_edit_dialog_open = False
    client_edit_target_id = ""
    project_create_dialog_open = False
    project_edit_dialog_open = False
    project_edit_target_id = ""
    task_create_dialog_open = False
    task_edit_dialog_open = False
    task_edit_target_id = ""
    financial_entry_tab_open = False
    budget_goal_create_dialog_open = False
    budget_goal_edit_dialog_open = False
    budget_goal_edit_target_id = ""
    job_history_create_dialog_open = False
    job_history_edit_dialog_open = False
    job_history_edit_target_id = ""
    job_role_create_dialog_open = False
    job_role_edit_dialog_open = False
    job_role_edit_target_id = ""
    compensation_history_create_dialog_open = False
    compensation_history_edit_dialog_open = False
    compensation_history_edit_target_id = ""
    employee_profile_create_dialog_open = False
    employee_profile_edit_dialog_open = False
    employee_profile_edit_target_id = ""
    profile_form = EmployeeProfileForm(prefix="ep_create", **people_form_kwargs)
    profile_edit_form = EmployeeProfileForm(prefix="ep_edit", **people_form_kwargs)
    job_history_form = JobHistoryForm(prefix="jh_create", **people_form_kwargs)
    job_history_edit_form = JobHistoryForm(prefix="jh_edit", **people_form_kwargs)
    job_role_form = JobRoleForm(prefix="jr_create")
    job_role_edit_form = JobRoleForm(prefix="jr_edit")
    compensation_form = CompensationHistoryForm(
        prefix="ch_create", **people_form_kwargs
    )
    compensation_history_edit_form = CompensationHistoryForm(
        prefix="ch_edit", **people_form_kwargs
    )
    financial_entry_form = FinancialEntryManualForm(workspace=ws)
    budget_goal_form = BudgetGoalForm(prefix="goal_create", workspace=ws)
    budget_goal_edit_form = BudgetGoalForm(prefix="goal_edit", workspace=ws)

    if request.method == "POST":
        action = request.POST.get("action")
        if not access.allows_action(ADMIN_CONFIG_ACTION_PERMISSIONS, action):
            messages.error(request, ACTION_DENIED_MESSAGE)
            return redirect("admin-config")
        if action == "update_member_access":
            # Só o dono chega aqui: a ação não está no mapa de permissões do moderador.
            try:
                target_user_id = int(request.POST.get("user_id", ""))
            except (TypeError, ValueError):
                target_user_id = 0
            membership = (
                Membership.objects.filter(user_id=target_user_id, workspace=ws)
                .select_related("workspace")
                .first()
            )
            if membership is None:
                messages.error(request, "Membro não encontrado neste workspace.")
            else:
                try:
                    set_member_access(
                        membership,
                        role=(request.POST.get("role") or "").strip(),
                        permissions=request.POST.getlist("permissions"),
                    )
                except ValidationError as exc:
                    messages.error(request, " ".join(exc.messages))
                else:
                    messages.success(request, "Nível de acesso atualizado.")
            return _admin_config_redirect_hash("#admin-config-ws-membros")
        elif action == "create_employee_profile":
            profile_form = EmployeeProfileForm(
                request.POST, prefix="ep_create", **people_form_kwargs
            )
            if profile_form.is_valid():
                candidate = profile_form.save(commit=False)
                if EmployeeProfile.objects.filter(
                    workspace=ws, user=candidate.user
                ).exists():
                    profile_form.add_error(
                        "user",
                        "Já existe vínculo para este colaborador neste workspace.",
                    )
                else:
                    candidate.workspace = ws
                    candidate.save()
                    messages.success(request, "Vínculo empregatício cadastrado.")
                    return _admin_config_redirect_hash("#admin-config-ws-vinculo")
            profile_edit_form = EmployeeProfileForm(
                prefix="ep_edit", **people_form_kwargs
            )
            employee_profile_create_dialog_open = True
        elif action == "update_employee_profile":
            ep = (
                EmployeeProfile.objects.filter(
                    pk=request.POST.get("employee_profile_id"),
                    workspace=ws,
                )
                .select_related("user")
                .first()
            )
            if ep is None:
                messages.error(request, "Vínculo inválido.")
                return _admin_config_redirect_hash("#admin-config-ws-vinculo")
            if not access.can_manage_member(ep.user_id):
                messages.error(request, PROTECTED_MEMBER_MESSAGE)
                return _admin_config_redirect_hash("#admin-config-ws-vinculo")
            profile_edit_form = EmployeeProfileForm(
                request.POST, prefix="ep_edit", instance=ep, **people_form_kwargs
            )
            if profile_edit_form.is_valid():
                profile_edit_form.save()
                messages.success(request, "Vínculo empregatício atualizado.")
                return _admin_config_redirect_hash("#admin-config-ws-vinculo")
            profile_form = EmployeeProfileForm(prefix="ep_create", **people_form_kwargs)
            employee_profile_edit_dialog_open = True
            employee_profile_edit_target_id = str(ep.pk)
        elif action == "delete_employee_profile":
            deleted, _ = (
                EmployeeProfile.objects.filter(
                    pk=request.POST.get("employee_profile_id"),
                    workspace=ws,
                )
                .exclude(user_id__in=access.protected_user_ids)
                .delete()
            )
            if deleted:
                messages.success(request, "Vínculo removido.")
            else:
                messages.error(request, "Vínculo não encontrado.")
            return _admin_config_redirect_hash("#admin-config-ws-vinculo")
        elif action == "create_job_history":
            job_history_form = JobHistoryForm(
                request.POST, prefix="jh_create", **people_form_kwargs
            )
            if job_history_form.is_valid():
                job_history_form.save()
                messages.success(request, "Cargo cadastrado.")
                return _admin_config_redirect_hash("#admin-config-ws-cargos")
            job_history_edit_form = JobHistoryForm(
                prefix="jh_edit", **people_form_kwargs
            )
            job_role_form = JobRoleForm(prefix="jr_create")
            job_role_edit_form = JobRoleForm(prefix="jr_edit")
            job_history_create_dialog_open = True
        elif action == "update_job_history":
            jh = (
                JobHistory.objects.filter(
                    pk=request.POST.get("job_history_id"),
                    employee_profile__workspace=ws,
                )
                .select_related("employee_profile")
                .first()
            )
            if jh is None:
                messages.error(request, "Registro de cargo inválido.")
                return _admin_config_redirect_hash("#admin-config-ws-cargos")
            if not access.can_manage_member(jh.employee_profile.user_id):
                messages.error(request, PROTECTED_MEMBER_MESSAGE)
                return _admin_config_redirect_hash("#admin-config-ws-cargos")
            job_history_edit_form = JobHistoryForm(
                request.POST, prefix="jh_edit", instance=jh, **people_form_kwargs
            )
            if job_history_edit_form.is_valid():
                job_history_edit_form.save()
                messages.success(request, "Cargo atualizado.")
                return _admin_config_redirect_hash("#admin-config-ws-cargos")
            job_history_form = JobHistoryForm(prefix="jh_create", **people_form_kwargs)
            job_role_form = JobRoleForm(prefix="jr_create")
            job_role_edit_form = JobRoleForm(prefix="jr_edit")
            job_history_edit_dialog_open = True
            job_history_edit_target_id = str(jh.pk)
        elif action == "delete_job_history":
            deleted, _ = (
                JobHistory.objects.filter(
                    pk=request.POST.get("job_history_id"),
                    employee_profile__workspace=ws,
                )
                .exclude(employee_profile__user_id__in=access.protected_user_ids)
                .delete()
            )
            (
                messages.success(request, "Cargo removido.")
                if deleted
                else messages.error(request, "Registro de cargo não encontrado.")
            )
            return _admin_config_redirect_hash("#admin-config-ws-cargos")
        elif action == "create_job_role":
            job_role_form = JobRoleForm(request.POST, prefix="jr_create")
            if job_role_form.is_valid():
                try:
                    job_role_form.save(
                        workspace=ws,
                        created_by=request.user,
                        updated_by=request.user,
                    )
                except IntegrityError:
                    job_role_form.add_error(
                        "name", "Já existe cargo com este nome no workspace."
                    )
                else:
                    messages.success(request, "Cargo criado.")
                    return _admin_config_redirect_hash("#admin-config-ws-cargos")
            job_history_form = JobHistoryForm(prefix="jh_create", **people_form_kwargs)
            job_history_edit_form = JobHistoryForm(
                prefix="jh_edit", **people_form_kwargs
            )
            job_role_edit_form = JobRoleForm(prefix="jr_edit")
            job_role_create_dialog_open = True
        elif action == "update_job_role":
            role = JobRole.objects.filter(
                pk=request.POST.get("job_role_id"),
                workspace=ws,
            ).first()
            if role is None:
                messages.error(request, "Cargo inválido.")
                return _admin_config_redirect_hash("#admin-config-ws-cargos")
            job_role_edit_form = JobRoleForm(
                request.POST, prefix="jr_edit", instance=role
            )
            if job_role_edit_form.is_valid():
                try:
                    job_role_edit_form.save(
                        workspace=ws,
                        updated_by=request.user,
                    )
                except IntegrityError:
                    job_role_edit_form.add_error(
                        "name", "Já existe cargo com este nome no workspace."
                    )
                else:
                    messages.success(request, "Cargo atualizado.")
                    return _admin_config_redirect_hash("#admin-config-ws-cargos")
            job_history_form = JobHistoryForm(prefix="jh_create", **people_form_kwargs)
            job_history_edit_form = JobHistoryForm(
                prefix="jh_edit", **people_form_kwargs
            )
            job_role_form = JobRoleForm(prefix="jr_create")
            job_role_edit_dialog_open = True
            job_role_edit_target_id = str(role.pk)
        elif action == "delete_job_role":
            role = JobRole.objects.filter(
                pk=request.POST.get("job_role_id"),
                workspace=ws,
            ).first()
            if role is None:
                messages.error(request, "Cargo não encontrado.")
                return _admin_config_redirect_hash("#admin-config-ws-cargos")
            if JobHistory.objects.filter(job_role=role).exists():
                messages.error(
                    request, "Não é possível excluir cargo que já possui histórico."
                )
                return _admin_config_redirect_hash("#admin-config-ws-cargos")
            role.delete()
            messages.success(request, "Cargo removido.")
            return _admin_config_redirect_hash("#admin-config-ws-cargos")
        elif action == "create_compensation_history":
            compensation_form = CompensationHistoryForm(
                request.POST, prefix="ch_create", **people_form_kwargs
            )
            if compensation_form.is_valid():
                compensation_form.save()
                messages.success(request, "Remuneração cadastrada.")
                return _admin_config_redirect_hash("#admin-config-ws-remuneracao")
            compensation_history_edit_form = CompensationHistoryForm(
                prefix="ch_edit", **people_form_kwargs
            )
            compensation_history_create_dialog_open = True
        elif action == "update_compensation_history":
            ch = (
                CompensationHistory.objects.filter(
                    pk=request.POST.get("compensation_history_id"),
                    employee_profile__workspace=ws,
                )
                .select_related("employee_profile", "employee_profile__user")
                .first()
            )
            if ch is None:
                messages.error(request, "Registro de remuneração inválido.")
                return _admin_config_redirect_hash("#admin-config-ws-remuneracao")
            if not access.can_manage_member(ch.employee_profile.user_id):
                messages.error(request, "Sem permissão para alterar esta remuneração.")
                return _admin_config_redirect_hash("#admin-config-ws-remuneracao")
            compensation_history_edit_form = CompensationHistoryForm(
                request.POST, prefix="ch_edit", instance=ch, **people_form_kwargs
            )
            if compensation_history_edit_form.is_valid():
                compensation_history_edit_form.save()
                messages.success(request, "Remuneração atualizada.")
                return _admin_config_redirect_hash("#admin-config-ws-remuneracao")
            compensation_form = CompensationHistoryForm(
                prefix="ch_create", **people_form_kwargs
            )
            compensation_history_edit_dialog_open = True
            compensation_history_edit_target_id = str(ch.pk)
        elif action == "delete_compensation_history":
            ch = (
                CompensationHistory.objects.filter(
                    pk=request.POST.get("compensation_history_id"),
                    employee_profile__workspace=ws,
                )
                .select_related("employee_profile", "employee_profile__user")
                .first()
            )
            if ch is None:
                messages.error(request, "Registro de remuneração não encontrado.")
                return _admin_config_redirect_hash("#admin-config-ws-remuneracao")
            if not access.can_manage_member(ch.employee_profile.user_id):
                messages.error(request, "Sem permissão para excluir esta remuneração.")
                return _admin_config_redirect_hash("#admin-config-ws-remuneracao")
            ch.delete()
            messages.success(request, "Remuneração removida.")
            return _admin_config_redirect_hash("#admin-config-ws-remuneracao")
        elif action == "create_financial_entry":
            financial_entry_form = FinancialEntryManualForm(request.POST, workspace=ws)
            if financial_entry_form.is_valid():
                financial_entry_form.save(
                    workspace=ws,
                    created_by=request.user,
                    updated_by=request.user,
                )
                messages.success(request, "Lançamento financeiro cadastrado.")
                return _admin_config_redirect_hash("#admin-config-ws-caixa")
            financial_entry_tab_open = True
        elif action in (
            "set_financial_entry_processing",
            "approve_financial_entry",
            "reject_financial_entry",
        ):
            fin = FinancialEntry.objects.filter(
                pk=request.POST.get("financial_entry_id"),
                workspace=ws,
                flow_type=FinancialEntry.FlowType.OUTFLOW,
            ).first()
            if fin is None:
                messages.error(request, "Lançamento financeiro inválido para revisão.")
                return _admin_config_redirect_hash("#admin-config-ws-caixa")
            fin.updated_by = request.user
            fin.decision_note = (request.POST.get("decision_note") or "").strip()
            if action == "set_financial_entry_processing":
                fin.approval_status = FinancialEntry.ApprovalStatus.PROCESSING
                fin.approved_by = None
                fin.approved_at = None
                fin.rejected_by = None
                fin.rejected_at = None
                fin.save()
                messages.success(request, "Saída movida para processamento.")
            elif action == "approve_financial_entry":
                fin.approval_status = FinancialEntry.ApprovalStatus.APPROVED
                fin.approved_by = request.user
                fin.approved_at = timezone.now()
                fin.rejected_by = None
                fin.rejected_at = None
                fin.save()
                messages.success(request, "Saída aprovada e aplicada ao caixa real.")
            else:
                fin.approval_status = FinancialEntry.ApprovalStatus.REJECTED
                fin.rejected_by = request.user
                fin.rejected_at = timezone.now()
                fin.approved_by = None
                fin.approved_at = None
                fin.save()
                messages.success(request, "Saída reprovada.")
            return _admin_config_redirect_hash("#admin-config-ws-caixa")
        elif action == "create_budget_goal":
            budget_goal_form = BudgetGoalForm(
                request.POST, prefix="goal_create", workspace=ws
            )
            if budget_goal_form.is_valid():
                budget_goal_form.save(
                    workspace=ws,
                    created_by=request.user,
                    updated_by=request.user,
                )
                messages.success(request, "Meta financeira cadastrada.")
                return _admin_config_redirect_hash("#admin-config-ws-metas")
            budget_goal_edit_form = BudgetGoalForm(prefix="goal_edit", workspace=ws)
            budget_goal_create_dialog_open = True
        elif action == "update_budget_goal":
            goal = BudgetGoal.objects.filter(
                pk=request.POST.get("budget_goal_id"),
                workspace=ws,
            ).first()
            if goal is None:
                messages.error(request, "Meta inválida.")
                return _admin_config_redirect_hash("#admin-config-ws-metas")
            budget_goal_edit_form = BudgetGoalForm(
                request.POST,
                prefix="goal_edit",
                instance=goal,
                workspace=ws,
            )
            if budget_goal_edit_form.is_valid():
                budget_goal_edit_form.save(
                    workspace=ws,
                    updated_by=request.user,
                )
                messages.success(request, "Meta financeira atualizada.")
                return _admin_config_redirect_hash("#admin-config-ws-metas")
            budget_goal_form = BudgetGoalForm(prefix="goal_create", workspace=ws)
            budget_goal_edit_dialog_open = True
            budget_goal_edit_target_id = str(
                request.POST.get("budget_goal_id") or goal.pk
            )
        elif action == "delete_budget_goal":
            deleted, _ = BudgetGoal.objects.filter(
                pk=request.POST.get("budget_goal_id"),
                workspace=ws,
            ).delete()
            (
                messages.success(request, "Meta financeira removida.")
                if deleted
                else messages.error(request, "Meta financeira não encontrada.")
            )
            return _admin_config_redirect_hash("#admin-config-ws-metas")
        elif action == "update_workspace_avatar":
            handle_workspace_avatar_upload(request, ws)
            return redirect("admin-config")
        elif action == "remove_workspace_avatar":
            if remove_workspace_avatar(ws):
                messages.success(request, "Logo do workspace removida.")
            else:
                messages.info(request, "Este workspace ainda não possui logo.")
            return redirect("admin-config")
        elif action == "create_client":
            client_form = ClientCreateForm(request.POST, prefix="cli_create")
            if client_form.is_valid():
                client_form.save(
                    workspace=ws, created_by=request.user, updated_by=request.user
                )
                messages.success(request, "Cliente criado.")
                return _admin_config_redirect_hash("#admin-config-ws-clientes")
            client_create_dialog_open = True
        elif action == "update_client":
            client = Client.objects.filter(
                pk=request.POST.get("client_id"), workspace=ws
            ).first()
            if client is None:
                messages.error(request, "Cliente inválido.")
                return _admin_config_redirect_hash("#admin-config-ws-clientes")
            client_edit_form = ClientCreateForm(
                request.POST, prefix="cli_edit", instance=client
            )
            if client_edit_form.is_valid():
                client_edit_form.save(workspace=ws, updated_by=request.user)
                messages.success(request, "Cliente atualizado.")
                return _admin_config_redirect_hash("#admin-config-ws-clientes")
            client_form = ClientCreateForm(prefix="cli_create")
            client_edit_dialog_open = True
            client_edit_target_id = str(request.POST.get("client_id") or client.pk)
        elif action == "delete_client":
            deleted, _ = Client.objects.filter(
                pk=request.POST.get("client_id"), workspace=ws
            ).delete()
            (
                messages.success(request, "Cliente removido.")
                if deleted
                else messages.error(request, "Cliente não encontrado.")
            )
            return _admin_config_redirect_hash("#admin-config-ws-clientes")
        elif action == "create_project":
            project_form = ProjectCreateForm(
                request.POST, prefix="prj_create", workspace=ws
            )
            if project_form.is_valid():
                project_form.save(
                    workspace=ws, created_by=request.user, updated_by=request.user
                )
                messages.success(request, "Projeto criado.")
                return _admin_config_redirect_hash("#admin-config-ws-projetos")
            project_create_dialog_open = True
        elif action == "update_project":
            project = Project.objects.filter(
                pk=request.POST.get("project_id"), workspace=ws
            ).first()
            if project is None:
                messages.error(request, "Projeto inválido.")
                return _admin_config_redirect_hash("#admin-config-ws-projetos")
            project_edit_form = ProjectCreateForm(
                request.POST, prefix="prj_edit", workspace=ws, instance=project
            )
            if project_edit_form.is_valid():
                project_edit_form.save(workspace=ws, updated_by=request.user)
                messages.success(request, "Projeto atualizado.")
                return _admin_config_redirect_hash("#admin-config-ws-projetos")
            project_form = ProjectCreateForm(prefix="prj_create", workspace=ws)
            project_edit_dialog_open = True
            project_edit_target_id = str(request.POST.get("project_id") or project.pk)
        elif action == "delete_project":
            deleted, _ = Project.objects.filter(
                pk=request.POST.get("project_id"), workspace=ws
            ).delete()
            (
                messages.success(request, "Projeto removido.")
                if deleted
                else messages.error(request, "Projeto não encontrado.")
            )
            return _admin_config_redirect_hash("#admin-config-ws-projetos")
        elif action == "create_task":
            task_form = TaskCreateForm(request.POST, prefix="tsk_create", workspace=ws)
            if task_form.is_valid():
                task_form.save()
                messages.success(request, "Tarefa criada.")
                return _admin_config_redirect_hash("#admin-config-ws-tarefas")
            task_create_dialog_open = True
        elif action == "update_task":
            task = Task.objects.filter(
                pk=request.POST.get("task_id"), project__workspace=ws
            ).first()
            if task is None:
                messages.error(request, "Tarefa inválida.")
                return _admin_config_redirect_hash("#admin-config-ws-tarefas")
            task_edit_form = TaskCreateForm(
                request.POST, prefix="tsk_edit", workspace=ws, instance=task
            )
            if task_edit_form.is_valid():
                task_edit_form.save()
                messages.success(request, "Tarefa atualizada.")
                return _admin_config_redirect_hash("#admin-config-ws-tarefas")
            task_form = TaskCreateForm(prefix="tsk_create", workspace=ws)
            task_edit_dialog_open = True
            task_edit_target_id = str(request.POST.get("task_id") or task.pk)
        elif action == "delete_task":
            deleted, _ = Task.objects.filter(
                pk=request.POST.get("task_id"), project__workspace=ws
            ).delete()
            (
                messages.success(request, "Tarefa removida.")
                if deleted
                else messages.error(request, "Tarefa não encontrada.")
            )
            return _admin_config_redirect_hash("#admin-config-ws-tarefas")
    # Cada aba só recebe dados se o setor estiver liberado; o resto fica vazio.
    show_records = access.can_view("cadastros")
    show_team = access.can_view("equipe")
    show_finance = access.can_view("financeiro")
    can_manage_team = access.can_manage("equipe")

    clients = _only_if(
        show_records, Client.objects.filter(workspace=ws).order_by("name")
    )
    projects = _only_if(
        show_records,
        Project.objects.filter(workspace=ws).select_related("client").order_by("name"),
    )
    tasks = _only_if(
        show_records,
        Task.objects.filter(project__workspace=ws)
        .select_related("project", "project__client")
        .order_by("project__name", "name"),
    )
    # Clientes e projetos ativos alimentam os seletores de Projetos, Tarefas e Membros.
    show_active_lists = show_records or show_team
    active_clients = _only_if(
        show_active_lists,
        Client.objects.filter(workspace=ws, is_active=True).order_by("name"),
    )
    active_projects = _only_if(
        show_active_lists,
        Project.objects.filter(workspace=ws, is_active=True)
        .select_related("client")
        .order_by("name"),
    )
    member_rows = _admin_config_member_rows(ws) if show_team else []
    for row in member_rows:
        user = row["user"]
        row["avatar_url"] = user_avatar_url(user)
        linked_cids = {uc.client_id for uc in row["client_links"]}
        row["linked_client_ids"] = linked_cids
        linked_pids = {up.project_id for up in row["project_links"]}
        row["linked_project_ids"] = linked_pids
        row["manageable"] = can_manage_team and access.can_manage_member(user.pk)
    employee_profiles = _only_if(
        show_team,
        EmployeeProfile.objects.filter(workspace=ws)
        .select_related("user", "current_job_role")
        .order_by("user__email"),
    )
    latest_job_by_profile = (
        {
            item.employee_profile_id: item
            for item in JobHistory.objects.filter(
                employee_profile__workspace=ws,
                end_date__isnull=True,
            ).select_related("employee_profile")
        }
        if show_team
        else {}
    )
    compensation_history_visible = (
        list(
            CompensationHistory.objects.filter(employee_profile__workspace=ws)
            .select_related("employee_profile", "employee_profile__user")
            .order_by("employee_profile__user__email", "-start_date")
        )
        if _can_view_compensation(access)
        else []
    )
    _annotate_compensation_display(compensation_history_visible)
    job_history_entries = _only_if(
        show_team,
        JobHistory.objects.filter(employee_profile__workspace=ws)
        .select_related("employee_profile", "employee_profile__user", "job_role")
        .order_by("employee_profile__user__email", "-start_date", "-pk"),
    )
    job_roles = _only_if(
        show_team, JobRole.objects.filter(workspace=ws).order_by("name", "pk")
    )
    financial_entries = _only_if(
        show_finance,
        FinancialEntry.objects.filter(workspace=ws)
        .select_related("client", "project", "user", "created_by", "updated_by")
        .order_by("-occurred_on", "-pk"),
    )
    financial_review_entries = _only_if(
        show_finance,
        FinancialEntry.objects.filter(workspace=ws)
        .review_queue()
        .select_related("client", "project", "user")
        .order_by("occurred_on", "pk"),
    )
    budget_goals = _only_if(
        show_finance,
        BudgetGoal.visible_for_user(workspace=ws, user=request.user)
        .select_related("client", "project", "created_by", "updated_by")
        .order_by("-created_at", "-pk"),
    )
    workspace_cash_balance = Decimal("0")
    workspace_cash_inflows = Decimal("0")
    workspace_cash_outflows = Decimal("0")
    if show_finance:
        financial_summary = (
            FinancialEntry.objects.filter(workspace=ws)
            .effective_for_balance()
            .aggregate(
                inflows=Sum(
                    "amount", filter=Q(flow_type=FinancialEntry.FlowType.INFLOW)
                ),
                outflows=Sum(
                    "amount", filter=Q(flow_type=FinancialEntry.FlowType.OUTFLOW)
                ),
            )
        )
        workspace_cash_balance = calculate_workspace_balance(ws)
        workspace_cash_inflows = financial_summary["inflows"] or Decimal("0")
        workspace_cash_outflows = financial_summary["outflows"] or Decimal("0")
    birthdays_preview = _upcoming_birthdays(ws) if show_team else []

    ctx.update(
        {
            "config_workspace": ws,
            "config_workspace_avatar_url": workspace_avatar_url(ws),
            "client_form": client_form,
            "client_edit_form": client_edit_form,
            "client_create_dialog_open": client_create_dialog_open,
            "client_edit_dialog_open": client_edit_dialog_open,
            "client_edit_target_id": client_edit_target_id,
            "project_form": project_form,
            "project_edit_form": project_edit_form,
            "project_create_dialog_open": project_create_dialog_open,
            "project_edit_dialog_open": project_edit_dialog_open,
            "project_edit_target_id": project_edit_target_id,
            "task_form": task_form,
            "task_edit_form": task_edit_form,
            "task_create_dialog_open": task_create_dialog_open,
            "task_edit_dialog_open": task_edit_dialog_open,
            "task_edit_target_id": task_edit_target_id,
            "financial_entry_tab_open": financial_entry_tab_open,
            "budget_goal_create_dialog_open": budget_goal_create_dialog_open,
            "budget_goal_edit_dialog_open": budget_goal_edit_dialog_open,
            "budget_goal_edit_target_id": budget_goal_edit_target_id,
            "clients": clients,
            "projects": projects,
            "tasks": tasks,
            "active_clients": active_clients,
            "active_projects": active_projects,
            "member_rows": member_rows,
            "member_count": len(member_rows),
            "client_count": clients.count(),
            "project_count": projects.count(),
            "task_count": tasks.count(),
            "employee_profiles": employee_profiles,
            "latest_job_by_profile": latest_job_by_profile,
            "compensation_history": compensation_history_visible,
            "financial_entries": financial_entries[:50],
            "financial_review_entries": financial_review_entries[:50],
            "budget_goals": budget_goals[:50],
            "workspace_cash_balance": _format_brl_money(workspace_cash_balance),
            "workspace_cash_inflows": _format_brl_money(workspace_cash_inflows),
            "workspace_cash_outflows": _format_brl_money(workspace_cash_outflows),
            "employee_profile_form": profile_form,
            "employee_profile_edit_form": profile_edit_form,
            "employee_profile_create_dialog_open": employee_profile_create_dialog_open,
            "employee_profile_edit_dialog_open": employee_profile_edit_dialog_open,
            "employee_profile_edit_target_id": employee_profile_edit_target_id,
            "job_history_form": job_history_form,
            "job_history_edit_form": job_history_edit_form,
            "job_history_entries": job_history_entries,
            "job_history_create_dialog_open": job_history_create_dialog_open,
            "job_history_edit_dialog_open": job_history_edit_dialog_open,
            "job_history_edit_target_id": job_history_edit_target_id,
            "job_role_form": job_role_form,
            "job_role_edit_form": job_role_edit_form,
            "job_roles": job_roles,
            "job_role_create_dialog_open": job_role_create_dialog_open,
            "job_role_edit_dialog_open": job_role_edit_dialog_open,
            "job_role_edit_target_id": job_role_edit_target_id,
            "compensation_history_form": compensation_form,
            "compensation_history_edit_form": compensation_history_edit_form,
            "compensation_history_create_dialog_open": compensation_history_create_dialog_open,
            "compensation_history_edit_dialog_open": compensation_history_edit_dialog_open,
            "compensation_history_edit_target_id": compensation_history_edit_target_id,
            "financial_entry_form": financial_entry_form,
            "budget_goal_form": budget_goal_form,
            "budget_goal_edit_form": budget_goal_edit_form,
            "birthdays_preview": birthdays_preview,
            "access_sectors": SECTORS,
        }
    )
    return render(request, page_admin + "configuration.html", context=ctx)


@platform_admin_required
@admin_active_workspace_required
def admin_account(request):
    user = request.user
    assert isinstance(user, User)
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "update_avatar":
            handle_user_avatar_upload(request, user)
            return redirect("admin-account")
        if action == "remove_avatar":
            if remove_user_avatar(user):
                messages.success(request, "Foto de perfil removida.")
            else:
                messages.info(request, "Você ainda não possui foto de perfil.")
            return redirect("admin-account")
    return render(
        request,
        page_admin + "account.html",
        context=_admin_context(request),
    )


@platform_admin_required
def admin_workspaces_create(request):
    if request.method == "POST":
        form = WorkspaceCreateForm(request.POST)
        if form.is_valid():
            ws = form.save(commit=False)
            ws.owner = request.user
            ws.save()
            messages.success(request, "Workspace criado com sucesso.")
            return redirect("admin-workspaces")
    else:
        form = WorkspaceCreateForm()
    return render(
        request,
        page_admin + "workspaces_create.html",
        context={
            **_admin_context(request),
            "form": form,
        },
    )


@workspace_management_required(owner_needs_selection=False)
@require_workspace_permission("equipe.manage")
def admin_members_add(request):
    user = request.user
    assert isinstance(user, User)
    access: WorkspaceAccess = request.workspace_access
    # O dono escolhe entre os seus workspaces; o moderador só adiciona no workspace ativo.
    form_kwargs = (
        {"owner": user} if access.is_owner else {"workspace": access.workspace}
    )
    if request.method == "POST":
        form = MemberAddForm(request.POST, **form_kwargs)
        if form.is_valid():
            form.save()
            messages.success(request, "Membro vinculado ao workspace com sucesso.")
            return redirect("admin-members-add")
    else:
        form = MemberAddForm(**form_kwargs)
    return render(
        request,
        page_admin + "members_add.html",
        context={
            **_admin_context(request),
            "form": form,
        },
    )
