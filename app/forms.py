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

        if cnic and not re.fullmatch(r"[0-9]{13}", cnic):
            self.add_error(
                'cnic',
                'CNIC must contain exactly 13 digits (0-9).'
            )

        if not wallet:
            self.add_error(
                'wallet',
                'Please connect your MetaMask wallet.'
            )

        return cleaned_data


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
