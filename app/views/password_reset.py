from django.contrib.auth.views import (
    PasswordResetCompleteView,
    PasswordResetConfirmView,
    PasswordResetDoneView,
    PasswordResetView,
)
from django.urls import reverse_lazy
from django.utils import translation

from app.forms import PasswordResetRequestForm, PasswordResetSetForm

_RESET_TEMPLATE = "xperience/pages/public/"


class _PortugueseResetMixin:
    """Ativa pt-BR só nestas páginas, sem mudar o LANGUAGE_CODE do restante do site."""

    def dispatch(self, request, *args, **kwargs):
        translation.activate("pt-br")
        request.LANGUAGE_CODE = "pt-br"
        return super().dispatch(request, *args, **kwargs)


class PublicPasswordResetView(_PortugueseResetMixin, PasswordResetView):
    template_name = _RESET_TEMPLATE + "password_reset.html"
    email_template_name = "xperience/email/password_reset_email.txt"
    subject_template_name = "xperience/email/password_reset_subject.txt"
    form_class = PasswordResetRequestForm
    success_url = reverse_lazy("password_reset_done")


class PublicPasswordResetDoneView(_PortugueseResetMixin, PasswordResetDoneView):
    template_name = _RESET_TEMPLATE + "password_reset_done.html"


class PublicPasswordResetConfirmView(_PortugueseResetMixin, PasswordResetConfirmView):
    template_name = _RESET_TEMPLATE + "password_reset_confirm.html"
    form_class = PasswordResetSetForm
    success_url = reverse_lazy("password_reset_complete")


class PublicPasswordResetCompleteView(_PortugueseResetMixin, PasswordResetCompleteView):
    template_name = _RESET_TEMPLATE + "password_reset_complete.html"
