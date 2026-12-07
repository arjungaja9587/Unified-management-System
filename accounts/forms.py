from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.db import models

from accounts.models import User


class RegistrationForm(UserCreationForm):
    class AccountType(models.TextChoices):
        PERSONAL = "personal", "Personal workspace"
        ORGANIZATION = "organization", "Organization"

    account_type = forms.ChoiceField(choices=AccountType.choices)
    email = forms.EmailField()
    phone_number = forms.CharField(max_length=32, required=False)
    preferred_name = forms.CharField(max_length=80, required=False)
    organization_name = forms.CharField(max_length=160, required=False)
    organization_legal_name = forms.CharField(max_length=200, required=False)
    requested_role = forms.ChoiceField(choices=(), required=True)
    department = forms.CharField(max_length=120, required=False)
    course = forms.CharField(max_length=150, required=False)
    academic_year = forms.CharField(max_length=32, required=False)
    grade = forms.CharField(max_length=32, required=False)
    designation = forms.CharField(max_length=120, required=False)
    specialization = forms.CharField(max_length=120, required=False)
    professional_details = forms.CharField(
        max_length=2000,
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    additional_information = forms.CharField(
        max_length=2000,
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = (
            "username",
            "first_name",
            "last_name",
            "email",
            "phone_number",
            "preferred_name",
        )

    def __init__(self, *args, module=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["account_type"].widget.attrs["data-account-type"] = ""
        if module is not None:
            from permissions.models import Role

            role_choices = list(
                Role.objects.filter(
                    module=module,
                    is_system=True,
                )
                .order_by("level", "name")
                .values_list("pk", "name")
            )
            self.fields["requested_role"].choices = role_choices

    def clean(self):
        cleaned_data = super().clean()
        if not cleaned_data.get("requested_role"):
            self.add_error("requested_role", "Select a role for this management system.")
        if (
            cleaned_data.get("account_type") == self.AccountType.ORGANIZATION
            and not cleaned_data.get("organization_name", "").strip()
        ):
            self.add_error("organization_name", "Enter your organization name.")
        return cleaned_data


class ProfileSettingsForm(forms.ModelForm):
    class Meta:
        model = User
        fields = (
            "first_name",
            "last_name",
            "email",
            "phone_number",
            "preferred_name",
        )
