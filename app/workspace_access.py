"""
Níveis de acesso à gestão de um workspace.

- Dono (``Workspace.owner``, administrador da plataforma): acesso total, como sempre foi.
- Moderador (``Membership.role == "moderator"``): membro promovido pelo dono, com permissões
  por setor no formato ``"<setor>.<nível>"`` (``view`` ou ``manage``).

O Mural da gestão não entra nos setores: continua exclusivo do dono.
Novos setores entram só no registro ``SECTORS``; não exigem migração.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from typing import Iterable, Mapping

from django.core.exceptions import ValidationError
from django.http import HttpRequest
from django.urls import reverse

from app.models import Membership, User, Workspace
from app.workspace_session import (
    attach_admin_workspace_to_request,
    resolve_member_workspace,
)

VIEW = "view"
MANAGE = "manage"

ACTION_DENIED_MESSAGE = "Você não tem permissão para executar esta ação."
PROTECTED_MEMBER_MESSAGE = "Moderadores não alteram dados do dono do workspace, de outros moderadores nem os próprios."


@dataclass(frozen=True)
class Sector:
    key: str
    label: str
    description: str
    levels: tuple[str, ...] = (VIEW, MANAGE)

    @property
    def has_manage(self) -> bool:
        return MANAGE in self.levels


SECTORS: tuple[Sector, ...] = (
    Sector(
        "dashboard",
        "Dashboard",
        "Indicadores operacionais: horas apontadas por departamento, colaborador e projeto.",
        levels=(VIEW,),
    ),
    Sector(
        "financeiro",
        "Financeiro",
        "Caixa e metas. Com o Dashboard liberado, mostra também os blocos financeiros.",
    ),
    Sector(
        "remuneracao",
        "Remuneração",
        "Salários e valor-hora. Com o Dashboard liberado, mostra também o custo da equipe.",
    ),
    Sector(
        "equipe",
        "Equipe",
        "Membros, vínculo empregatício, cargos, departamento do membro e acessos a clientes e projetos.",
    ),
    Sector(
        "estrutura",
        "Estrutura",
        "Templates de apontamento, expedientes e departamentos.",
    ),
    Sector(
        "cadastros",
        "Cadastros",
        "Clientes, projetos e tarefas.",
    ),
)

SECTOR_KEYS: tuple[str, ...] = tuple(sector.key for sector in SECTORS)
VALID_PERMISSIONS: tuple[str, ...] = tuple(
    f"{sector.key}.{level}" for sector in SECTORS for level in sector.levels
)

ASSIGNABLE_ROLES: tuple[str, ...] = (Membership.ROLE_USER, Membership.ROLE_MODERATOR)

# Páginas da gestão e as permissões que as abrem (basta uma), na ordem do menu.
PAGE_PERMISSIONS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("dashboard", "admin-dashboard", ("dashboard.view",)),
    ("home", "admin-home", ("estrutura.view", "equipe.view")),
    (
        "config",
        "admin-config",
        ("financeiro.view", "cadastros.view", "equipe.view", "remuneracao.view"),
    ),
)

# Ação (campo ``action`` do POST) → permissão exigida. Ação fora do mapa é só do dono.
ADMIN_CONFIG_ACTION_PERMISSIONS: Mapping[str, str] = {
    "create_employee_profile": "equipe.manage",
    "update_employee_profile": "equipe.manage",
    "delete_employee_profile": "equipe.manage",
    "create_job_history": "equipe.manage",
    "update_job_history": "equipe.manage",
    "delete_job_history": "equipe.manage",
    "create_job_role": "equipe.manage",
    "update_job_role": "equipe.manage",
    "delete_job_role": "equipe.manage",
    "create_compensation_history": "remuneracao.manage",
    "update_compensation_history": "remuneracao.manage",
    "delete_compensation_history": "remuneracao.manage",
    "create_financial_entry": "financeiro.manage",
    "set_financial_entry_processing": "financeiro.manage",
    "approve_financial_entry": "financeiro.manage",
    "reject_financial_entry": "financeiro.manage",
    "create_budget_goal": "financeiro.manage",
    "update_budget_goal": "financeiro.manage",
    "delete_budget_goal": "financeiro.manage",
    "create_client": "cadastros.manage",
    "update_client": "cadastros.manage",
    "delete_client": "cadastros.manage",
    "create_project": "cadastros.manage",
    "update_project": "cadastros.manage",
    "delete_project": "cadastros.manage",
    "create_task": "cadastros.manage",
    "update_task": "cadastros.manage",
    "delete_task": "cadastros.manage",
}

ADMIN_HOME_ACTION_PERMISSIONS: Mapping[str, str] = {
    "create_template": "estrutura.manage",
    "update_template": "estrutura.manage",
    "delete_template": "estrutura.manage",
    "create_schedule": "estrutura.manage",
    "update_schedule": "estrutura.manage",
    "delete_schedule": "estrutura.manage",
    "create_department": "estrutura.manage",
    "update_department": "estrutura.manage",
    "delete_department": "estrutura.manage",
    "assign_user_department": "equipe.manage",
    "delete_user_department": "equipe.manage",
}


@dataclass(frozen=True)
class WorkspaceAccess:
    """O que o usuário da requisição pode ver e gerenciar na gestão do workspace ativo."""

    workspace: Workspace | None
    user_id: int
    is_owner: bool
    permissions: frozenset[str] = frozenset()

    def can_view(self, sector: str) -> bool:
        if self.is_owner:
            return True
        return (
            f"{sector}.{VIEW}" in self.permissions
            or f"{sector}.{MANAGE}" in self.permissions
        )

    def can_manage(self, sector: str) -> bool:
        if self.is_owner:
            return True
        return f"{sector}.{MANAGE}" in self.permissions

    def has_permission(self, permission: str) -> bool:
        sector, _, level = permission.partition(".")
        if level == MANAGE:
            return self.can_manage(sector)
        if level == VIEW:
            return self.can_view(sector)
        return False

    def has_any_permission(self, *permissions: str) -> bool:
        return any(self.has_permission(permission) for permission in permissions)

    @cached_property
    def view(self) -> dict[str, bool]:
        """Para templates: ``workspace_access.view.financeiro``."""
        return {key: self.can_view(key) for key in SECTOR_KEYS}

    @cached_property
    def manage(self) -> dict[str, bool]:
        """Para templates: ``workspace_access.manage.cadastros``."""
        return {key: self.can_manage(key) for key in SECTOR_KEYS}

    @cached_property
    def pages(self) -> dict[str, bool]:
        """Para templates: ``workspace_access.pages.dashboard``."""
        return {
            page: self.has_any_permission(*permissions)
            for page, _url_name, permissions in PAGE_PERMISSIONS
        }

    @cached_property
    def landing_url(self) -> str:
        """Primeira área que o usuário pode abrir; destino dos bloqueios de página."""
        if self.is_owner:
            return reverse("admin-home")
        for page, url_name, _permissions in PAGE_PERMISSIONS:
            if self.pages[page]:
                return reverse(url_name)
        return reverse("user-home")

    @cached_property
    def protected_user_ids(self) -> frozenset[int]:
        """Pessoas cujos dados um moderador não altera: o dono, os moderadores e ele mesmo."""
        if self.is_owner or self.workspace is None:
            return frozenset()
        moderator_ids = Membership.objects.filter(
            workspace=self.workspace,
            role=Membership.ROLE_MODERATOR,
        ).values_list("user_id", flat=True)
        return frozenset({self.workspace.owner_id, self.user_id, *moderator_ids})

    def can_manage_member(self, target_user_id: int | None) -> bool:
        if self.is_owner:
            return True
        return (
            target_user_id is not None and target_user_id not in self.protected_user_ids
        )

    def allows_action(
        self, action_permissions: Mapping[str, str], action: str | None
    ) -> bool:
        """Ação de formulário: o dono passa sempre; o moderador só com a permissão mapeada."""
        if self.is_owner:
            return True
        permission = action_permissions.get(action or "")
        return permission is not None and self.has_permission(permission)


def stored_permissions(membership: Membership) -> frozenset[str]:
    """Permissões gravadas no vínculo, ignorando o que não existir mais no registro."""
    raw = membership.permissions
    if membership.role != Membership.ROLE_MODERATOR or not isinstance(raw, list):
        return frozenset()
    return frozenset(item for item in raw if item in VALID_PERMISSIONS)


def normalize_permissions(permissions: Iterable[str]) -> list[str]:
    """Valida contra o registro, faz ``manage`` implicar ``view`` e devolve na ordem do registro."""
    requested = {str(item).strip() for item in permissions if str(item).strip()}
    unknown = sorted(requested.difference(VALID_PERMISSIONS))
    if unknown:
        raise ValidationError(f"Permissão desconhecida: {', '.join(unknown)}.")
    for sector in SECTORS:
        if f"{sector.key}.{MANAGE}" in requested:
            requested.add(f"{sector.key}.{VIEW}")
    return [permission for permission in VALID_PERMISSIONS if permission in requested]


def set_member_access(
    membership: Membership,
    *,
    role: str,
    permissions: Iterable[str],
) -> Membership:
    """Define o nível do membro no workspace; voltar para membro zera as permissões."""
    if membership.user_id == membership.workspace.owner_id:
        raise ValidationError("O dono do workspace já tem acesso total.")
    if role not in ASSIGNABLE_ROLES:
        raise ValidationError("Nível de acesso inválido.")
    if role == Membership.ROLE_MODERATOR:
        normalized = normalize_permissions(permissions)
        if not normalized:
            raise ValidationError("Selecione ao menos um setor para o moderador.")
    else:
        normalized = []
    membership.role = role
    membership.permissions = normalized
    membership.save(update_fields=["role", "permissions"])
    return membership


def owner_access(user: User, workspace: Workspace | None) -> WorkspaceAccess:
    return WorkspaceAccess(workspace=workspace, user_id=user.pk, is_owner=True)


def moderator_access(user: User, workspace: Workspace | None) -> WorkspaceAccess | None:
    """Acesso de moderador no workspace, ou ``None`` para quem não modera nada nele."""
    if workspace is None:
        return None
    membership = Membership.objects.filter(
        user=user,
        workspace=workspace,
        role=Membership.ROLE_MODERATOR,
    ).first()
    if membership is None:
        return None
    permissions = stored_permissions(membership)
    if not permissions:
        return None
    return WorkspaceAccess(
        workspace=workspace,
        user_id=user.pk,
        is_owner=False,
        permissions=permissions,
    )


def resolve_workspace_access(
    request: HttpRequest, user: User
) -> WorkspaceAccess | None:
    """
    Dono: workspace ativo da gestão (mesmo fluxo de ``attach_admin_workspace_to_request``).
    Moderador: workspace ativo da área de membro, se o vínculo tiver permissões.
    """
    if user.platform_role == User.PlatformRole.ADMIN:
        attach_admin_workspace_to_request(request, user)
        return owner_access(user, request.active_admin_workspace)
    return moderator_access(user, resolve_member_workspace(request, user))
