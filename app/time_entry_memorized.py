"""
Pré-apontamentos memorizados e recorte de clientes/projetos/tarefas do membro.
"""

from __future__ import annotations

from datetime import time
from decimal import Decimal, InvalidOperation
from typing import Any

from django.core.exceptions import ValidationError

from app.models import (
    Client,
    MemorizedTimeEntry,
    Project,
    Task,
    TimeEntry,
    User,
    UserClient,
    UserProject,
    Workspace,
)
from app.time_entry_prepared import get_member_template_flags
from app.time_entry_timer import _json_bool

MEMORIZED_ENTRY_LIMIT = 12


def entry_access_querysets(user: User, ws: Workspace) -> dict[str, object]:
    """
    Clientes / projetos / tarefas que o membro pode usar nos apontamentos
    (UserClient / UserProject no workspace ativo).
    """
    client_ids = UserClient.objects.filter(user=user, workspace=ws).values_list(
        "client_id", flat=True
    )
    project_ids = UserProject.objects.filter(user=user, workspace=ws).values_list(
        "project_id", flat=True
    )
    clients = Client.objects.filter(
        pk__in=client_ids, workspace=ws, is_active=True
    ).order_by("name")
    projects = (
        Project.objects.filter(pk__in=project_ids, workspace=ws, is_active=True)
        .select_related("client")
        .order_by("client__name", "name")
    )
    tasks = (
        Task.objects.filter(
            project_id__in=project_ids,
            is_active=True,
        )
        .select_related("project", "project__client")
        .order_by("project__name", "name")
    )
    return {
        "entry_clients": clients,
        "entry_projects": projects,
        "entry_tasks": tasks,
    }


def list_memorized_entries(user: User, workspace: Workspace):
    return (
        MemorizedTimeEntry.objects.filter(user=user, workspace=workspace)
        .select_related("client", "project", "task")
        .order_by("-created_at", "-pk")
    )


def memorized_entry_payload(entry: MemorizedTimeEntry) -> dict[str, Any]:
    hours = None
    if entry.hours is not None:
        hours = format(entry.hours, "f")
    start_time = entry.start_time.strftime("%H:%M") if entry.start_time else None
    end_time = entry.end_time.strftime("%H:%M") if entry.end_time else None
    return {
        "id": entry.pk,
        "entry_mode": entry.entry_mode,
        "hours": hours,
        "start_time": start_time,
        "end_time": end_time,
        "client_id": entry.client_id,
        "client_name": entry.client.name if entry.client_id else "",
        "project_id": entry.project_id,
        "project_name": entry.project.name if entry.project_id else "",
        "task_id": entry.task_id,
        "task_name": entry.task.name if entry.task_id else "",
        "entry_type": entry.entry_type,
        "entry_type_label": entry.get_entry_type_display() if entry.entry_type else "",
        "description": entry.description,
        "is_overtime": entry.is_overtime,
    }


def _optional_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError("Identificador numérico inválido.") from exc


def _parse_hours(value: Any) -> Decimal:
    try:
        hours = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValidationError("Horas inválidas.") from exc
    if hours <= 0:
        raise ValidationError("Informe um valor de horas maior que zero.")
    return hours


def _parse_time(value: Any, field_label: str) -> time:
    if not value or not isinstance(value, str):
        raise ValidationError(f"Informe o horário de {field_label}.")
    raw = value.strip()
    try:
        parsed = time.fromisoformat(raw)
    except ValueError as exc:
        raise ValidationError(f"Horário de {field_label} inválido.") from exc
    return parsed.replace(second=0, microsecond=0)


def _assert_access(
    user: User,
    workspace: Workspace,
    *,
    client_id: int | None,
    project_id: int | None,
    task_id: int | None,
) -> None:
    access = entry_access_querysets(user, workspace)
    allowed_clients = set(access["entry_clients"].values_list("pk", flat=True))
    allowed_projects = set(access["entry_projects"].values_list("pk", flat=True))
    allowed_tasks = set(access["entry_tasks"].values_list("pk", flat=True))
    if client_id is not None and client_id not in allowed_clients:
        raise ValidationError("Você não tem acesso a este cliente.")
    if project_id is not None and project_id not in allowed_projects:
        raise ValidationError("Você não tem acesso a este projeto.")
    if task_id is not None and task_id not in allowed_tasks:
        raise ValidationError("Você não tem acesso a esta tarefa.")


def create_memorized_entry(
    user: User,
    workspace: Workspace,
    payload: dict[str, Any],
) -> tuple[MemorizedTimeEntry, bool]:
    """
    Cria um pré-apontamento memorizado.

    Devolve ``(entrada, criada)``. Duplicata idêntica devolve a existente com ``criada=False``.
    """
    flags = get_member_template_flags(user, workspace)
    if not flags["configured"]:
        raise ValidationError(
            "Template de apontamento não configurado para o seu departamento."
        )

    ws_raw = payload.get("workspace_id")
    if ws_raw is None or int(ws_raw) != workspace.pk:
        raise ValidationError("Workspace inválido.")

    mode = (payload.get("entry_mode") or "").strip()
    if mode not in (
        MemorizedTimeEntry.EntryMode.DURATION,
        MemorizedTimeEntry.EntryMode.TIME_RANGE,
    ):
        raise ValidationError(
            "Memorize apenas apontamentos por horas ou por intervalo."
        )

    hours = None
    start_time = None
    end_time = None
    if mode == MemorizedTimeEntry.EntryMode.DURATION:
        hours = _parse_hours(payload.get("hours"))
    else:
        start_time = _parse_time(payload.get("start_time"), "início")
        end_time = _parse_time(payload.get("end_time"), "fim")
        if end_time <= start_time:
            raise ValidationError(
                "O horário de fim deve ser maior que o de início no mesmo dia."
            )

    client_id = _optional_int(payload.get("client_id"))
    project_id = _optional_int(payload.get("project_id"))
    task_id = _optional_int(payload.get("task_id"))
    description = (
        (payload.get("description") or "").strip()
        if payload.get("description") is not None
        else ""
    )
    entry_type = (payload.get("entry_type") or "").strip()
    is_overtime = _json_bool(payload.get("is_overtime"))

    if flags["use_client"] and client_id is None:
        raise ValidationError("Selecione um cliente.")
    if flags["use_project"] and project_id is None:
        raise ValidationError("Selecione um projeto.")
    if flags["use_task"] and task_id is None:
        raise ValidationError("Selecione uma tarefa.")
    if flags["use_type"] and entry_type not in TimeEntry.allowed_entry_type_values():
        raise ValidationError("Selecione o tipo de apontamento.")
    if entry_type and entry_type not in TimeEntry.allowed_entry_type_values():
        raise ValidationError("Tipo de apontamento inválido.")

    _assert_access(
        user,
        workspace,
        client_id=client_id,
        project_id=project_id,
        task_id=task_id,
    )

    existing = MemorizedTimeEntry.objects.filter(
        user=user,
        workspace=workspace,
        entry_mode=mode,
        hours=hours,
        start_time=start_time,
        end_time=end_time,
        client_id=client_id,
        project_id=project_id,
        task_id=task_id,
        entry_type=entry_type,
        description=description,
        is_overtime=is_overtime,
    ).first()
    if existing is not None:
        return existing, False

    if list_memorized_entries(user, workspace).count() >= MEMORIZED_ENTRY_LIMIT:
        raise ValidationError(
            f"Você já memorizou o limite de {MEMORIZED_ENTRY_LIMIT} apontamentos neste workspace."
        )

    entry = MemorizedTimeEntry(
        user=user,
        workspace=workspace,
        entry_mode=mode,
        hours=hours,
        start_time=start_time,
        end_time=end_time,
        client_id=client_id,
        project_id=project_id,
        task_id=task_id,
        entry_type=entry_type,
        description=description,
        is_overtime=is_overtime,
    )
    entry.save()
    return entry, True


def delete_memorized_entry(user: User, workspace: Workspace, pk: int) -> bool:
    """Remove um apontamento memorizado do próprio usuário. ``False`` se não existir."""
    deleted, _ = MemorizedTimeEntry.objects.filter(
        pk=pk,
        user=user,
        workspace=workspace,
    ).delete()
    return deleted > 0
