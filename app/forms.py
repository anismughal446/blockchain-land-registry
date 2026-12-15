import re
from django import forms
from django.contrib.auth.forms import UserCreationForm
from . import models
from .models import User, AdministrativeArea, Land
from app.government_access import area_ids_for_user


class SignUpForm(UserCreationForm):
    first_name = forms.CharField(required=True, max_length=150, label='First Name')
    last_name = forms.CharField(required=True, max_length=150, label='Last Name')
    email = forms.EmailField(required=True, label='Email Address')
    phone = forms.CharField(required=True, max_length=20, label='Mobile Number')

    class Meta:
        model = User
        fields = (
            'first_name',
            'last_name',
            'username',
            'email',
            'phone',
            'account_type',
            'cnic',
            'wallet',
            'password1',
            'password2',
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields['account_type'].label = 'Account Type'
        self.fields['account_type'].help_text = (
            'Choose Buyer, Seller, or Both. You can change this later.'
        )
        self.fields['cnic'].label = 'CNIC'
        self.fields['wallet'].label = 'MetaMask Wallet'
        self.fields['password1'].label = 'Password'
        self.fields['password2'].label = 'Confirm Password'

    def clean(self):
        cleaned_data = super().clean()

        username = cleaned_data.get('username')
        email = cleaned_data.get('email')
        phone = cleaned_data.get('phone')
        cnic = cleaned_data.get('cnic')
        wallet = cleaned_data.get('wallet')

        if email:
            email = email.strip().lower()
            cleaned_data['email'] = email
            if User.objects.filter(email__iexact=email).exists():
                self.add_error(
                    'email',
                    'An account with this email address already exists.'
                )

        if phone and not re.fullmatch(r'(?:03[0-9]{9}|\+923[0-9]{9})', phone):
            self.add_error(
                'phone',
                'Enter a valid Pakistani mobile number: 03XXXXXXXXX or +923XXXXXXXXX.'
            )

        if username and len(username) < 5:
            self.add_error(
                'username',
                'Minimum 5 characters required'
            )

        if cnic:
            cnic = cnic.strip()
            cleaned_data['cnic'] = cnic

            if not re.fullmatch(r"[0-9]{13}", cnic):
                self.add_error(
                    'cnic',
                    'CNIC must contain exactly 13 digits (0-9).'
                )
            else:
                existing_cnic = User.objects.filter(cnic=cnic)
                if self.instance and self.instance.pk:
                    existing_cnic = existing_cnic.exclude(
                        pk=self.instance.pk
                    )

                if existing_cnic.exists():
                    self.add_error(
                        'cnic',
                        'An account with this CNIC is already registered.'
                    )

        if not wallet:
            self.add_error(
                'wallet',
                'Please connect your MetaMask wallet.'
            )

        return cleaned_data


class UserProfileForm(forms.ModelForm):
    email = forms.EmailField(
        required=True,
        label="Email Address",
        widget=forms.EmailInput(attrs={
            "class": "form-control",
            "autocomplete": "email",
        }),
    )

    phone = forms.CharField(
        required=False,
        max_length=20,
        label="Mobile Number",
        widget=forms.TextInput(attrs={
            "class": "form-control",
            "placeholder": "03XXXXXXXXX or +923XXXXXXXXX",
            "autocomplete": "tel",
        }),
    )

    class Meta:
        model = User
        fields = (
            "first_name",
            "last_name",
            "email",
            "phone",
            "address",
            "account_type",
        )
        widgets = {
            "first_name": forms.TextInput(attrs={
                "class": "form-control",
                "autocomplete": "given-name",
            }),
            "last_name": forms.TextInput(attrs={
                "class": "form-control",
                "autocomplete": "family-name",
            }),
            "address": forms.Textarea(attrs={
                "class": "form-control",
                "rows": 3,
                "placeholder": "Enter your current address",
            }),
            "account_type": forms.Select(attrs={
                "class": "form-control",
            }),
        }

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()

        duplicate = User.objects.filter(
            email__iexact=email
        ).exclude(pk=self.instance.pk)

        if duplicate.exists():
            raise forms.ValidationError(
                "An account with this email address already exists."
            )

        return email

    def clean_phone(self):
        phone = (self.cleaned_data.get("phone") or "").strip()

        if phone and not re.fullmatch(
            r"(?:03[0-9]{9}|\+923[0-9]{9})",
            phone
        ):
            raise forms.ValidationError(
                "Enter a valid Pakistani mobile number: "
                "03XXXXXXXXX or +923XXXXXXXXX."
            )

        return phone


class GovernmentLandParcelForm(forms.ModelForm):
    class Meta:
        model = models.GovernmentLandParcel
        fields = (
            "official_parcel_no",
            "administrative_area",
            "khasra_no",
            "khata_no",
            "khatoni_no",
            "land_type",
            "area",
            "area_unit",
            "status",
            "application_land",
            "source",
            "source_version",
            "remarks",
        )

        widgets = {
            "official_parcel_no": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Official parcel number",
                }
            ),
            "administrative_area": forms.Select(
                attrs={"class": "form-control"}
            ),
            "khasra_no": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Khasra number",
                }
            ),
            "khata_no": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Khata number",
                }
            ),
            "khatoni_no": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Khatoni number",
                }
            ),
            "land_type": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Residential, Agricultural, Commercial, etc.",
                }
            ),
            "area": forms.NumberInput(
                attrs={
                    "class": "form-control",
                    "step": "0.0001",
                    "min": "0",
                    "placeholder": "Parcel area",
                }
            ),
            "area_unit": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Marla, Kanal, Acre, Sq Ft, etc.",
                }
            ),
            "status": forms.Select(
                attrs={"class": "form-control"}
            ),
            "application_land": forms.Select(
                attrs={"class": "form-control"}
            ),
            "source": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Official source / department",
                }
            ),
            "source_version": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "Dataset or source version",
                }
            ),
            "remarks": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 4,
                    "placeholder": "Official remarks or notes",
                }
            ),
        }

    def clean(self):
        cleaned_data = super().clean()
        area = cleaned_data.get("administrative_area")
        application_land = cleaned_data.get("application_land")

        if application_land is None:
            return cleaned_data

        # A linked land record must have an official government record.
        try:
            official_record = application_land.official_record
        except models.OfficialLandRecord.DoesNotExist:
            self.add_error(
                "application_land",
                "The selected land has no official land record.",
            )
            return cleaned_data

        if not official_record.government_verified:
            self.add_error(
                "application_land",
                "The selected official land record is not government-verified.",
            )

        if official_record.status != "active":
            self.add_error(
                "application_land",
                "Only an active official land record can be linked.",
            )

        if (
            area is not None
            and official_record.administrative_area_id != area.pk
        ):
            self.add_error(
                "administrative_area",
                "Parcel jurisdiction must match the official land record.",
            )

        # Prevent linking the same land to a second parcel.
        existing = models.GovernmentLandParcel.objects.filter(
            application_land=application_land
        ).exclude(pk=self.instance.pk)

        if existing.exists():
            self.add_error(
                "application_land",
                "This land is already linked to another government parcel.",
            )

        return cleaned_data

    def clean_official_parcel_no(self):
        value = self.cleaned_data.get("official_parcel_no", "").strip()

        if not value:
            raise forms.ValidationError(
                "Official parcel number is required."
            )

        return value

    def clean_area(self):
        area = self.cleaned_data.get("area")

        if area is not None and area <= 0:
            raise forms.ValidationError(
                "Parcel area must be greater than zero."
            )

        return area

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)

        # Fail closed if this government form is used without a user.
        if user is None or not getattr(user, "is_authenticated", False):
            self.fields["administrative_area"].queryset = (
                AdministrativeArea.objects.none()
            )
            self.fields["application_land"].queryset = Land.objects.none()
        elif user.is_superuser:
            # Preserve unrestricted superuser access.
            self.fields["administrative_area"].queryset = (
                AdministrativeArea.objects.filter(is_active=True)
                .order_by("area_type", "name")
            )
            self.fields["application_land"].queryset = (
                Land.objects.select_related("user").order_by("id")
            )
        else:
            allowed_area_ids = area_ids_for_user(
                user,
                roles=(
                    "Government Officer",
                    "Land Registrar",
                ),
            )

            if not allowed_area_ids:
                self.fields["administrative_area"].queryset = (
                    AdministrativeArea.objects.none()
                )
                self.fields["application_land"].queryset = Land.objects.none()
            else:
                self.fields["administrative_area"].queryset = (
                    AdministrativeArea.objects.filter(
                        pk__in=allowed_area_ids,
                        is_active=True,
                    ).order_by("area_type", "name")
                )
                self.fields["application_land"].queryset = (
                    Land.objects.filter(
                        official_record__administrative_area_id__in=allowed_area_ids,
                        official_record__administrative_area__is_active=True,
                    )
                    .select_related("user")
                    .order_by("id")
                )

        self.fields["application_land"].required = False


class OfficialLandRecordForm(forms.ModelForm):
    """
    Government form for registering an official land record.

    Jurisdiction is derived from the confirmed GovernmentWorkflowCase.
    It is never accepted from user-submitted form data.
    """

    source_reference = forms.CharField(
        max_length=255,
        required=True,
        label="Official Source Reference",
        widget=forms.TextInput(attrs={
            "class": "form-control",
            "placeholder": "Official register, file, or source reference",
        }),
    )

    reason = forms.CharField(
        required=True,
        label="Registration Reason / Audit Note",
        widget=forms.Textarea(attrs={
            "class": "form-control",
            "rows": 4,
            "placeholder": "Explain the official basis for registering this record.",
        }),
    )

    class Meta:
        model = models.OfficialLandRecord
        fields = (
            "land",
            "official_record_no",
            "khasra_no",
            "khata_no",
            "khatoni_no",
            "mouza",
            "tehsil",
            "district",
            "province",
            "land_type",
            "source_reference",
            "evidence_document",
            "remarks",
        )

        widgets = {
            "land": forms.Select(attrs={"class": "form-control"}),
            "official_record_no": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Official land record number",
            }),
            "khasra_no": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Khasra number",
            }),
            "khata_no": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Khata number",
            }),
            "khatoni_no": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Khatoni number",
            }),
            "mouza": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Mouza / revenue estate",
            }),
            "tehsil": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Tehsil",
            }),
            "district": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "District",
            }),
            "province": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Province",
            }),
            "land_type": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Residential, agricultural, commercial, etc.",
            }),
            "evidence_document": forms.ClearableFileInput(attrs={
                "class": "form-control",
            }),
            "remarks": forms.Textarea(attrs={
                "class": "form-control",
                "rows": 4,
                "placeholder": "Additional official remarks",
            }),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)

        # Fail closed: no user means no eligible land applications.
        if user is None or not getattr(user, "is_authenticated", False):
            self.fields["land"].queryset = Land.objects.none()
            return

        eligible_land = (
            Land.objects.filter(
                government_workflow__administrative_area_confirmed=True,
                government_workflow__administrative_area__is_active=True,
                government_workflow__stage="approved",
                government_workflow__status="approved",
                official_record__isnull=True,
            )
            .select_related(
                "user",
                "government_workflow",
                "government_workflow__administrative_area",
            )
            .order_by("pk")
        )

        if user.is_superuser:
            self.fields["land"].queryset = eligible_land
            return

        allowed_area_ids = area_ids_for_user(
            user,
            roles=("Government Officer", "Land Registrar"),
        )

        if not allowed_area_ids:
            self.fields["land"].queryset = Land.objects.none()
            return

        self.fields["land"].queryset = eligible_land.filter(
            government_workflow__administrative_area_id__in=allowed_area_ids,
        )

    def clean_land(self):
        land = self.cleaned_data.get("land")

        if land is None:
            return land

        try:
            workflow = land.government_workflow
        except models.GovernmentWorkflowCase.DoesNotExist:
            raise forms.ValidationError(
                "This land has no government workflow."
            )

        if (
            workflow.stage != "approved"
            or workflow.status != "approved"
        ):
            raise forms.ValidationError(
                "The government application must receive final Land Registrar "
                "approval before an official record can be registered."
            )

        if (
            not workflow.administrative_area_confirmed
            or workflow.administrative_area_id is None
            or not workflow.administrative_area.is_active
        ):
            raise forms.ValidationError(
                "The land application must have a confirmed, active "
                "government jurisdiction."
            )

        if models.OfficialLandRecord.objects.filter(land=land).exists():
            raise forms.ValidationError(
                "An official land record already exists for this land."
            )

        return land

    def clean_source_reference(self):
        value = self.cleaned_data.get("source_reference", "").strip()

        if not value:
            raise forms.ValidationError(
                "An official source reference is required."
            )

        return value

    def clean_reason(self):
        value = self.cleaned_data.get("reason", "").strip()

        if len(value) < 10:
            raise forms.ValidationError(
                "Please provide an audit reason of at least 10 characters."
            )

        return value
