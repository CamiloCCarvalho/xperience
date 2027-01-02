from django import template

from app.forms import LoginForm

register = template.Library()


@register.inclusion_tag(
    "xperience/partials/public/login_modal.html", takes_context=True
)
def login_modal(context):
    """Modal de login do header público; a home entrega o form com os erros do POST."""
    login_form = context.get("login_form") or LoginForm(prefix="login")
    return {"login_form": login_form}
