"""
Cálculo centralizado de remuneração por apontamento (custo / valor a pagar).

Todas as fórmulas e a resolução da remuneração vigente pela data do apontamento
ficam aqui; ``app.financial`` apenas consome o resultado para ``FinancialEntry``.

Fórmulas (valor do apontamento = ``pay_amount``):

- **hourly**: ``pay_amount = horas_apontamento * hourly_rate`` (taxa vigente na data).

- **monthly (salário fixo)**: ``valor_hora = monthly_salary / estimated_monthly_hours``;
  ``pay_amount = horas_apontamento * valor_hora``. As horas estimadas são informadas
  pelo gestor (não dependem do expediente nem dos feriados do mês) e ficam congeladas
  em ``expected_month_hours_snapshot``.

Snapshots gravados antes desta regra permanecem como estão.
"""

from __future__ import annotations

from calendar import monthrange
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import TypedDict

from django.core.exceptions import ValidationError
from django.db import models

from app.models import CompensationHistory, EmployeeProfile, TimeEntry, User, Workspace


def quantize_money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def quantize_rate(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def time_entry_hours_decimal(entry: TimeEntry) -> Decimal:
    """
    Horas efetivas do apontamento salvo: prioriza ``hours`` (modo duração);
    caso contrário usa ``duration_minutes`` (intervalo/cronômetro após ``clean``).
    """
    if entry.hours is not None:
        return Decimal(str(entry.hours))
    if entry.duration_minutes is not None:
        return Decimal(entry.duration_minutes) / Decimal("60")
    raise ValidationError(
        "Apontamento salvo sem duração válida para cálculo de remuneração."
    )


def get_compensation_for_user_on_date(
    user: User, workspace: Workspace, on_date: date
) -> CompensationHistory:
    profile = EmployeeProfile.objects.filter(user=user, workspace=workspace).first()
    if profile is None:
        raise ValidationError(
            "Colaborador sem vínculo empregatício no workspace para cálculo de remuneração."
        )

    compensation = (
        CompensationHistory.objects.filter(
            employee_profile=profile, start_date__lte=on_date
        )
        .filter(models.Q(end_date__isnull=True) | models.Q(end_date__gte=on_date))
        .order_by("-start_date", "-pk")
        .first()
    )
    if compensation is None:
        raise ValidationError(
            "Não existe remuneração vigente para este colaborador na data do apontamento."
        )
    return compensation


def get_compensation_for_entry(entry: TimeEntry) -> CompensationHistory:
    return get_compensation_for_user_on_date(entry.user, entry.workspace, entry.date)


class PayComputationResult(TypedDict):
    amount: Decimal
    effective_hourly_rate: Decimal
    expected_month_hours: Decimal | None
    compensation_history_id: int


def compute_time_entry_pay(entry: TimeEntry) -> PayComputationResult:
    """
    Calcula valor monetário do apontamento e taxa-hora efetiva, sem gravar no banco.
    Exige ``status == saved`` e dados de duração coerentes com ``full_clean``.
    """
    if entry.status != TimeEntry.Status.SAVED:
        raise ValidationError(
            "Apenas apontamentos salvos têm valor de remuneração calculável."
        )

    compensation = get_compensation_for_entry(entry)
    hours = time_entry_hours_decimal(entry)

    if compensation.compensation_type == CompensationHistory.CompensationType.HOURLY:
        assert compensation.hourly_rate is not None
        rate = Decimal(str(compensation.hourly_rate))
        amount = quantize_money(rate * hours)
        return PayComputationResult(
            amount=amount,
            effective_hourly_rate=quantize_rate(rate),
            expected_month_hours=None,
            compensation_history_id=compensation.pk,
        )

    assert compensation.monthly_salary is not None
    salary = Decimal(str(compensation.monthly_salary))

    estimated = compensation.estimated_monthly_hours
    if estimated is None or estimated <= 0:
        raise ValidationError(
            "Informe as horas estimadas por mês (maiores que zero) para o salário fixo."
        )
    estimated_dec = Decimal(str(estimated))
    effective = salary / estimated_dec
    amount = quantize_money(effective * hours)
    return PayComputationResult(
        amount=amount,
        effective_hourly_rate=quantize_rate(effective),
        expected_month_hours=estimated_dec.quantize(
            Decimal("0.0001"), rounding=ROUND_HALF_UP
        ),
        compensation_history_id=compensation.pk,
    )


def compute_and_assign_pay_snapshots(entry: TimeEntry) -> None:
    """Preenche (ou limpa) os campos de snapshot monetário no próprio ``entry``."""
    if entry.status != TimeEntry.Status.SAVED:
        entry.pay_amount_snapshot = None
        entry.effective_hourly_rate_snapshot = None
        entry.expected_month_hours_snapshot = None
        entry.compensation_history_snapshot_id = None
        return
    data = compute_time_entry_pay(entry)
    entry.pay_amount_snapshot = data["amount"]
    entry.effective_hourly_rate_snapshot = data["effective_hourly_rate"]
    entry.expected_month_hours_snapshot = data["expected_month_hours"]
    entry.compensation_history_snapshot_id = data["compensation_history_id"]


def day_pay_totals_for_calendar(
    user: User, workspace: Workspace, year: int, month: int
) -> dict[date, Decimal]:
    """Soma ``pay_amount_snapshot`` por dia (apenas salvos) — backend para o calendário."""
    last = monthrange(year, month)[1]
    start = date(year, month, 1)
    end = date(year, month, last)
    totals: dict[date, Decimal] = {}
    for row in (
        TimeEntry.objects.saved_only()
        .filter(user=user, workspace=workspace, date__gte=start, date__lte=end)
        .values("date", "pay_amount_snapshot")
    ):
        d = row["date"]
        if not isinstance(d, date):
            continue
        snap = row.get("pay_amount_snapshot")
        if snap is None:
            continue
        piece = Decimal(str(snap))
        totals[d] = totals.get(d, Decimal("0")) + piece
    return totals
