"""Controle de cadastro público de administradores (gestores / assinantes)."""

from django.conf import settings


def public_admin_registration_enabled() -> bool:
    """
    Quando False (padrão), só o superusuário cria gestores em /admin/.
    Gestores continuam criando membros e moderadores nos workspaces.
    """
    return bool(getattr(settings, "ALLOW_PUBLIC_ADMIN_REGISTRATION", False))
