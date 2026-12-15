from app.portal_views import RolePortalView, PortalAccessDeniedView
from app.monitoring_views import SystemMonitoringDashboard, system_metrics_api
from app.tax_views import UserTaxAssessments, pay_tax_assessment
from app.title_views import land_chain_of_title
from app.fbr_views import fbr_clearance
from app.person_views import person_properties
from app.status_views import offer_status
from app.fraud_views import fraud_alerts
from app.cert_views import my_certificates, certificate_pdf, certificate_verify
from app.inheritance_views import inheritance_calculator
from app.nadra_mock import nadra_mock_verify
from app.bank_views import bank_mortgages
from app.analytics_views import tax_analytics
from .views import (
    prepare_land_upload,
    verify_land_upload,
    GovernmentLandParcelCreate,
)
from django.urls import path
from django.conf import settings
from django.contrib.auth import views as auth_views
from app.views import *

class PostOnlyLogoutView(auth_views.LogoutView):
    """Require POST for logout and retain Django CSRF protection."""
    http_method_names = ["post", "options"]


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
    # Disabled legacy private-key/property form; use the current land workflow.
    path('register/', Register.as_view(), name='register'),

    path('dashboard/', Dashboard.as_view(), name='dashboard'),
    path('verify-user/', VerifyUser.as_view(), name='verify-user'),
    path('verify-land/', VerifyLand.as_view(), name='verify-land'),
    path('land-transfer/', LandTransfer.as_view(), name='land-transfer'),
    path('user/dashboard/', UserDashboard.as_view(), name='user-dashboard'),
    path('user/profile/', user_profile_update, name='user-profile'),
    path('user/identity-verification/', identity_verification, name='identity-verification'),
    path('portal/citizen/', RolePortalView.as_view(portal_key='citizen'), name='citizen-portal'),

    path('portal/patwari/', RolePortalView.as_view(portal_key='patwari'), name='patwari-portal'),
    path('portal/kanungo/', RolePortalView.as_view(portal_key='kanungo'), name='kanungo-portal'),
    path('portal/tehsildar/', RolePortalView.as_view(portal_key='tehsildar'), name='tehsildar-portal'),
    path('portal/government-officer/', RolePortalView.as_view(portal_key='government-officer'), name='government-officer-portal'),
    path('portal/registrar/', RolePortalView.as_view(portal_key='registrar'), name='registrar-portal'),
    path('portal/fard/', RolePortalView.as_view(portal_key='fard'), name='fard-portal'),
    path('portal/auditor/', RolePortalView.as_view(portal_key='auditor'), name='auditor-portal'),
    path('portal/inspector/', RolePortalView.as_view(portal_key='inspector'), name='inspector-portal'),
    path('portal/judge/', RolePortalView.as_view(portal_key='judge'), name='judge-portal'),
    path('portal/bank/', RolePortalView.as_view(portal_key='bank'), name='bank-portal'),
    path('portal/fbr/', RolePortalView.as_view(portal_key='fbr'), name='fbr-portal'),
    path('portal/admin/', RolePortalView.as_view(portal_key='admin'), name='system-admin-portal'),
    path('monitoring/', SystemMonitoringDashboard.as_view(), name='system-monitoring'),
    path('monitoring/api/metrics/', system_metrics_api, name='system-monitoring-metrics'),
    path('portal/access-denied/', PortalAccessDeniedView.as_view(), name='portal-access-denied'),
    path('user/add-user-land/', UserAddLand.as_view(), name='user-add-land'),
    path('user/my-land/', UserMyLand.as_view(), name='my-land'),
    path(
        'user/land/<int:land_id>/map-correction/',
        citizen_land_map_correction,
        name='citizen-land-map-correction',
    ),
    path(
        'user/submit-government-workflow/',
        submit_government_workflow,
        name='submit-government-workflow',
    ),
    path(
        'government/workflows/',
        government_workflow_list,
        name='government-workflow-list',
    ),
    path(
        'government/workflow/<int:pk>/',
        government_workflow_detail,
        name='government-workflow-detail',
    ),
    path(
        'government/map-corrections/',
        government_land_map_correction_list,
        name='government-land-map-correction-list',
    ),
    path(
        'government/map-correction/<int:pk>/',
        government_land_map_correction_detail,
        name='government-land-map-correction-detail',
    ),
    path('user/request-fard/', request_fard, name='request-fard'),
    path(
        'government/land-records/',
        GovernmentLandRecordList.as_view(),
        name='government-land-records'
    ),
    path(
        'government/land-record/<int:pk>/',
        GovernmentLandRecordDetail.as_view(),
        name='government-land-record-detail'
    ),
    path(
        'government/land-record/<int:pk>/action/',
        government_official_land_record_action,
        name='government-official-land-record-action'
    ),
    path(
        'government/land-parcels/',
        GovernmentLandParcelList.as_view(),
        name='government-land-parcels'
    ),
    path(
        'government/land-parcel/add/',
        GovernmentLandParcelCreate.as_view(),
        name='government-land-parcel-create'
    ),
    path(
        'government/land-parcel/<int:pk>/action/',
        government_land_parcel_action,
        name='government-land-parcel-action'
    ),
    path(
        'government/land-parcel/<int:pk>/',
        GovernmentLandParcelDetail.as_view(),
        name='government-land-parcel-detail'
    ),
    path('government/fard-requests/', GovernmentFardRequests.as_view(), name='government-fard-requests'),
    path('government/fard-review/', government_fard_review, name='government-fard-review'),
    path('government/fard-decision/', government_fard_decision, name='government-fard-decision'),
    path('government/fard-issue/', government_issue_fard, name='government-fard-issue'),
    path('government/fard-revoke/', government_revoke_fard, name='government-fard-revoke'),
    path(
        'fard/verify/',
        verify_fard,
        name='verify-fard'
    ),
    path('government/fard/<int:pk>/', GovernmentFardDetail.as_view(), name='government-fard-detail'),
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
    path('user/tax-assessments/', UserTaxAssessments.as_view(), name='tax-assessments'),
    path('land/<int:pk>/title/', land_chain_of_title, name='land-chain-of-title'),
    path('government/tax-analytics/', tax_analytics, name='tax-analytics'),
    path('user/tax-assessment/<int:pk>/pay/', pay_tax_assessment, name='pay-tax-assessment'),
    path('bank/mortgages/', bank_mortgages, name='bank-mortgages'),
    path('user/nadra-mock-verify/', nadra_mock_verify, name='nadra-mock-verify'),
    path('user/inheritance/', inheritance_calculator, name='inheritance'),
    path('fbr/clearance/', fbr_clearance, name='fbr-clearance'),
    path('user/clearance-certificates/', my_certificates, name='clearance-certificates'),
    path('user/clearance-certificate/<int:land_id>/pdf/', certificate_pdf, name='clearance-certificate-pdf'),
    path('fbr/certificate/verify/', certificate_verify, name='clearance-certificate-verify'),
    path('government/official-land-record/add/', GovernmentOfficialLandRecordCreate.as_view(), name='government-official-land-record-create'),
    path('government/fraud-alerts/', fraud_alerts, name='fraud-alerts'),
    path('user/offer-status/', offer_status, name='offer-status'),
    path('government/person-properties/', person_properties, name='person-properties'),
    path('a/', ind),
    
    path(
       "accounts/login/",
       CustomLoginView.as_view(),
       name="login",
    ),
    path(
        "accounts/logout/",
        PostOnlyLogoutView.as_view(next_page=settings.LOGIN_URL),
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
            email_template_name="emails/password_reset_email.txt",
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

    path(
        'government/court-cases/new/',
        government_court_case_create,
        name='government-court-case-create',
    ),
    path(
        'government/court-cases/',
        government_court_case_list,
        name='government-court-cases',
    ),
    path(
        'government/court-case/<int:pk>/orders/new/',
        government_court_order_create,
        name='government-court-order-create',
    ),
    path(
        'government/court-case/<int:pk>/',
        government_court_case_detail,
        name='government-court-case-detail',
    ),
    path(
        'government/court-order/<int:pk>/verify/',
        verify_government_court_order,
        name='verify-government-court-order',
    ),
    path(
        'government/court-order/<int:pk>/update/',
        update_government_court_order,
        name='update-government-court-order',
    ),

    path(
        "government/reconciliation/",
        blockchain_reconciliation_incident_list,
        name="blockchain-reconciliation-incidents",
    ),
    path(
        "government/reconciliation/<int:pk>/",
        blockchain_reconciliation_incident_detail,
        name="blockchain-reconciliation-incident-detail",
    ),
    path(
        "government/reconciliation/<int:pk>/claim/",
        blockchain_reconciliation_incident_claim,
        name="blockchain-reconciliation-incident-claim",
    ),
]
