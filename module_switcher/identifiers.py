from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from audit.models import AuditLog
from audit.services import record_audit_event
from module_switcher.models import (
    IDConfiguration,
    IDSequence,
    IdentifierHistory,
)


DEFAULT_CONFIGURATIONS = {
    "student": ("student_register", "MCA", False, "-", 3, "never"),
    "employee": ("employee_id", "EMP", True, "-", 3, "yearly"),
    "inventory": ("product_id", "PRD", False, "-", 6, "never"),
    "hospital": ("patient_id", "PAT", True, "-", 4, "yearly"),
    "business_customer": ("customer_id", "CUS", False, "-", 6, "never"),
    "business_project": ("project_id", "PROJ", True, "-", 3, "yearly"),
    "business_invoice": ("invoice_id", "INV", True, "-", 3, "yearly"),
}


def preview_next_identifier(*, workspace, module, identifier_key, sequence_key="default", year=None):
    configuration = IDConfiguration.objects.filter(
        workspace=workspace,
        module=module,
        key=identifier_key,
        is_active=True,
    ).first()
    if configuration is None:
        defaults = DEFAULT_CONFIGURATIONS.get(identifier_key)
        if defaults is None:
            defaults = DEFAULT_CONFIGURATIONS.get(module.key)
        if defaults is None:
            raise ValidationError("No identifier configuration exists for this record.")
        _, prefix, include_year, separator, number_length, reset_period = defaults
        configuration = type("PreviewConfiguration", (), {
            "prefix": prefix,
            "include_year": include_year,
            "separator": separator,
            "number_length": number_length,
            "starting_sequence": 1,
            "reset_period": reset_period,
        })()

    period_key = ""
    if configuration.reset_period == IDConfiguration.ResetPeriod.YEARLY:
        period_key = str(year or timezone.localdate().year)
    sequence = (
        IDSequence.objects.filter(
            configuration__workspace=workspace,
            configuration__module=module,
            configuration__key=identifier_key,
            sequence_key=sequence_key,
            period_key=period_key,
        ).first()
        if getattr(configuration, "pk", None)
        else None
    )
    next_value = (
        sequence.last_value + 1
        if sequence is not None
        else configuration.starting_sequence
    )
    if identifier_key == "student" and sequence_key != "default":
        configuration.prefix = sequence_key
    return format_identifier(configuration, next_value, period_key)


def format_identifier(configuration, value, period_key=""):
    parts = [configuration.prefix]
    if configuration.include_year:
        parts.append(period_key or str(timezone.localdate().year))
    parts.append(str(value).zfill(configuration.number_length))
    return configuration.separator.join(part for part in parts if part)


@transaction.atomic
def reserve_identifier(
    *,
    workspace,
    module,
    identifier_key,
    sequence_key="default",
    year=None,
    actor=None,
    subject_type="",
    subject_id="",
):
    configuration = (
        IDConfiguration.objects.select_for_update()
        .filter(
            workspace=workspace,
            module=module,
            key=identifier_key,
            is_active=True,
        )
        .first()
    )
    if configuration is None:
        defaults = DEFAULT_CONFIGURATIONS.get(identifier_key)
        if defaults is None:
            defaults = DEFAULT_CONFIGURATIONS.get(module.key)
        if defaults is None:
            raise ValidationError("No identifier configuration exists for this record.")
        _, prefix, include_year, separator, number_length, reset_period = defaults
        configuration = IDConfiguration.objects.create(
            workspace=workspace,
            module=module,
            key=identifier_key,
            prefix=prefix,
            include_year=include_year,
            separator=separator,
            number_length=number_length,
            starting_sequence=1,
            reset_period=reset_period,
        )

    period_key = ""
    if configuration.reset_period == IDConfiguration.ResetPeriod.YEARLY:
        period_key = str(year or timezone.localdate().year)
    sequence, _ = IDSequence.objects.select_for_update().get_or_create(
        configuration=configuration,
        sequence_key=sequence_key,
        period_key=period_key,
        defaults={"last_value": configuration.starting_sequence - 1},
    )
    next_value = max(sequence.last_value + 1, configuration.starting_sequence)
    sequence.last_value = next_value
    sequence.save(update_fields=["last_value", "updated_at"])
    if identifier_key == "student" and sequence_key != "default":
        configuration.prefix = sequence_key
    identifier = format_identifier(configuration, next_value, period_key)

    record_audit_event(
        workspace=workspace,
        actor=actor,
        action=AuditLog.Action.CREATE,
        subject_type=subject_type or "module_switcher.identifier",
        subject_id=subject_id or identifier,
        metadata={
            "event": "identifier_reserved",
            "identifier_key": identifier_key,
            "identifier": identifier,
            "sequence_key": sequence_key,
        },
    )
    return identifier


@transaction.atomic
def modify_identifier(
    *,
    actor,
    workspace,
    configuration,
    new_identifier,
    subject_type,
    subject_id,
    reason="",
):
    if not getattr(actor, "is_authenticated", False) or not actor.is_superuser:
        raise ValidationError("Only a Super Admin can modify assigned identifiers.")
    new_identifier = new_identifier.strip()
    if not new_identifier:
        raise ValidationError({"identifier": "The identifier cannot be blank."})
    history = IdentifierHistory.objects.create(
        workspace=workspace,
        configuration=configuration,
        identifier=new_identifier,
        subject_type=subject_type,
        subject_id=str(subject_id),
        changed_by=actor,
        reason=reason,
    )
    record_audit_event(
        workspace=workspace,
        actor=actor,
        action=AuditLog.Action.UPDATE,
        subject_type=subject_type,
        subject_id=str(subject_id),
        metadata={
            "event": "identifier_modified",
            "identifier": new_identifier,
            "reason": reason,
        },
    )
    return history
