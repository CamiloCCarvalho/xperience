from decimal import Decimal

from django.db import migrations


def seed_plans(apps, schema_editor):
    SubscriptionPlan = apps.get_model("app", "SubscriptionPlan")
    plans = (
        ("standard", "Padrão", Decimal("49.90"), 1),
        ("premium", "Premium", Decimal("99.90"), 2),
    )
    for code, name, price, sort_order in plans:
        SubscriptionPlan.objects.update_or_create(
            code=code,
            defaults={
                "name": name,
                "monthly_price": price,
                "is_active": True,
                "sort_order": sort_order,
            },
        )


def unseed_plans(apps, schema_editor):
    SubscriptionPlan = apps.get_model("app", "SubscriptionPlan")
    SubscriptionPlan.objects.filter(code__in=["standard", "premium"]).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("app", "0025_subscription_plan"),
    ]

    operations = [
        migrations.RunPython(seed_plans, unseed_plans),
    ]
