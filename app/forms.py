from django import forms
from django.contrib.auth.forms import UserCreationForm
from .models import User


class SignUpForm(UserCreationForm):

    class Meta:
        model = User
        fields = (
            'username',
            'first_name',
            'last_name',
            'wallet',
            'cnic',
            'password1',
            'password2',
        )

    def clean(self):
        cleaned_data = super().clean()

        username = cleaned_data.get('username')
        cnic = cleaned_data.get('cnic')
        wallet = cleaned_data.get('wallet')

        if username and len(username) < 5:
            self.add_error(
                'username',
                'Minimum 5 characters required'
            )

        if cnic and len(cnic) < 13:
            self.add_error(
                'cnic',
                'CNIC should contain a minimum of 13 characters'
            )

        if not wallet:
            self.add_error(
                'wallet',
                'Please connect your MetaMask wallet.'
            )

        return cleaned_data
