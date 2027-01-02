from app.platform_registration import public_admin_registration_enabled


def public_site(request):
    return {
        "allow_public_admin_registration": public_admin_registration_enabled(),
    }
