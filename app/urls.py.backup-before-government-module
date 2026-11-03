from .views import prepare_land_upload, verify_land_upload
from django.urls import path
from django.conf import settings
from django.contrib.auth import views as auth_views
from app.views import *

urlpatterns = [
    path(
        'user/prepare-land-upload/',
        prepare_land_upload,
        name='prepare-land-upload'
    ),
    path(
        'user/verify-land-upload/',
        verify_land_upload,
        name='verify-land-upload'
    ),

    path('', Home.as_view(), name='home'), 
    path('new', NewContract.as_view(), name='new'),
    path('register/', Register.as_view(), name='register'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('dashboard/', Dashboard.as_view(), name='dashboard'),
    path('verify-user/', VerifyUser.as_view(), name='verify-user'),
    path('verify-land/', VerifyLand.as_view(), name='verify-land'),
    path('land-transfer/', LandTransfer.as_view(), name='land-transfer'),
    path('user/dashboard/', UserDashboard.as_view(), name='user-dashboard'),
    path('user/add-user-land/', UserAddLand.as_view(), name='user-add-land'),
    path('user/my-land/', UserMyLand.as_view(), name='my-land'),
    path('user/land-gellery/', UserLandGallery.as_view(), name='land-gellery'),
    path('user/sent-request/', UserSentRequest.as_view(), name='sent-request'),
    path(
        'user/verify-payment/',
        verify_payment_transaction,
        name='verify-payment'
    ),
    path(
        'user/prepare-land-transfer/',
        prepare_land_transfer,
        name='prepare-land-transfer'
    ),
    path(
        'user/verify-land-transfer/',
        verify_land_transfer,
        name='verify-land-transfer'
    ),
    path(
        'user/seller-land-transfer/',
        SellerLandTransfer.as_view(),
        name='seller-land-transfer'
    ),
    path('user/received-request/', UserReceivedRequest.as_view(), name='received-request'),
    path('land-transfer-history/', LandTransferHistory.as_view(), name='transfer-history'),
    path('a/', ind),
    
    path(
       "accounts/login/",
       CustomLoginView.as_view(),
       name="login",
    ),
     path(
        "accounts/logout/",
        auth_views.LogoutView.as_view(next_page=settings.LOGIN_URL),
        name="logout",
    ),
    path(
        "accounts/password_change/",
        auth_views.PasswordChangeView.as_view(
            template_name="registration/password_change_form.html"
        ),
        name="password_change",
    ),
    path(
        "accounts/password_change/done/",
        auth_views.PasswordChangeDoneView.as_view(
            template_name="registration/password_change_done.html"
        ),
        name="password_change_done",
    ),
    path(
        "accounts/password_reset/",
        auth_views.PasswordResetView.as_view(
            template_name="registration/password_reset_form.html",
            email_template_name="emails/password_reset_email.html",
            html_email_template_name="emails/password_reset_email.html",
            subject_template_name="emails/password_reset_subject.txt",
        ),
        name="password_reset",
    ),
    path(
        "accounts/password_reset/done/",
        auth_views.PasswordResetDoneView.as_view(
            template_name="registration/password_reset_done.html"
        ),
        name="password_reset_done",
    ),
    path(
        "accounts/reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="registration/password_reset_confirm.html"
        ),
        name="password_reset_confirm",
    ),
    path(
        "accounts/reset/done/",
        auth_views.PasswordResetCompleteView.as_view(
            template_name="registration/account_reset_done.html"
        ),
        name="password_reset_complete",
    ),
]
