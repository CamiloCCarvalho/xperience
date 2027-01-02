from functools import wraps
from typing import Callable, TypeVar

from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.http import HttpRequest, HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import redirect

from app.models import User
from app.workspace_access import ACTION_DENIED_MESSAGE, resolve_workspace_access
from app.workspace_session import (
    admin_owned_workspaces,
    attach_admin_workspace_to_request,
    resolve_member_workspace,
)

F = TypeVar("F", bound=Callable[..., HttpResponse])


def platform_admin_required(view_func: F) -> F:
    @wraps(view_func)
    def _wrapped(request: HttpRequest, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not isinstance(request.user, User):
            return HttpResponseForbidden()
        if request.user.platform_role != User.PlatformRole.ADMIN:
            return redirect("user-workspaces")
        return view_func(request, *args, **kwargs)

    return _wrapped  # type: ignore[return-value]


def admin_active_workspace_required(view_func: F) -> F:
    """Com 2+ workspaces próprios, exige um selecionado na sessão antes do Spaceon."""

    @wraps(view_func)
    def _wrapped(request: HttpRequest, *args, **kwargs):
        user = request.user
        if not isinstance(user, User):
            return HttpResponseForbidden()
        attach_admin_workspace_to_request(request, user)
        n = admin_owned_workspaces(user).count()
        if n >= 2 and request.active_admin_workspace is None:
            messages.warning(
                request,
                "Selecione um workspace na lista para continuar.",
            )
            return redirect("admin-workspaces")
        return view_func(request, *args, **kwargs)

    return _wrapped  # type: ignore[return-value]


def workspace_management_required(
    view_func: F | None = None,
    *,
    owner_needs_selection: bool = True,
):
    """
    Gestão do workspace: dono (administrador da plataforma) ou moderador com permissões.

    Preenche ``request.active_admin_workspace`` e ``request.workspace_access``. Para o dono vale
    o fluxo de sempre: com 2+ workspaces, exige um selecionado (``owner_needs_selection``).
    O moderador usa o workspace ativo da área de membro; os demais voltam para a área de membro.
    """

    def decorator(func: F) -> F:
        @wraps(func)
        def _wrapped(request: HttpRequest, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            user = request.user
            if not isinstance(user, User):
                return HttpResponseForbidden()
            access = resolve_workspace_access(request, user)
            if access is None:
                return redirect("user-workspaces")
            if access.is_owner:
                if (
                    owner_needs_selection
                    and access.workspace is None
                    and admin_owned_workspaces(user).count() >= 2
                ):
                    messages.warning(
                        request,
                        "Selecione um workspace na lista para continuar.",
                    )
                    return redirect("admin-workspaces")
            else:
                request.active_admin_workspace = access.workspace
            request.workspace_access = access
            return func(request, *args, **kwargs)

        return _wrapped  # type: ignore[return-value]

    if view_func is not None:
        return decorator(view_func)
    return decorator


def require_workspace_permission(*permissions: str, api: bool = False):
    """
    Exige ao menos uma das permissões ``setor.nível`` (o dono sempre passa).

    Usar depois de ``workspace_management_required``. Endpoints de fetch (``api=True``)
    respondem 403 em JSON; páginas mostram a mensagem e voltam para a área liberada.
    """

    def decorator(func: F) -> F:
        @wraps(func)
        def _wrapped(request: HttpRequest, *args, **kwargs):
            access = getattr(request, "workspace_access", None)
            if access is None:
                return HttpResponseForbidden()
            if not access.has_any_permission(*permissions):
                if api:
                    return JsonResponse(
                        {"ok": False, "error": ACTION_DENIED_MESSAGE}, status=403
                    )
                messages.error(
                    request, "Você não tem permissão para acessar esta área."
                )
                return redirect(access.landing_url)
            return func(request, *args, **kwargs)

        return _wrapped  # type: ignore[return-value]

    return decorator


def member_active_workspace_required(view_func: F) -> F:
    """Exige membro com workspace ativo na sessão e vínculo via Membership."""

    @wraps(view_func)
    def _wrapped(request: HttpRequest, *args, **kwargs):
        user = request.user
        if not isinstance(user, User):
            return HttpResponseForbidden()
        ws = resolve_member_workspace(request, user)
        if ws is None:
            messages.warning(
                request,
                "Selecione um workspace para continuar.",
            )
            return redirect("user-workspaces")
        request.active_member_workspace = ws
        return view_func(request, *args, **kwargs)

    return _wrapped  # type: ignore[return-value]


def platform_member_required(view_func: F) -> F:
    @wraps(view_func)
    def _wrapped(request: HttpRequest, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not isinstance(request.user, User):
            return HttpResponseForbidden()
        if request.user.platform_role == User.PlatformRole.ADMIN:
            return redirect("admin-workspaces")
        return view_func(request, *args, **kwargs)

    return _wrapped  # type: ignore[return-value]
