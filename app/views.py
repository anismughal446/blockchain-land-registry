from .forms import GovernmentLandParcelForm, OfficialLandRecordForm
import hashlib
import json
import random
import os
import logging
import math
from decimal import Decimal, InvalidOperation

from web3 import Web3
from web3.exceptions import TransactionNotFound

from django.conf import settings
from django.db import transaction
from django.db import IntegrityError, transaction
from django.db.models import Q, Prefetch
from django.core.files.base import ContentFile
from django.shortcuts import render, redirect, reverse, get_object_or_404
from django.views.generic.base import TemplateView
from django.views.generic import ListView, DetailView
from django.views.generic.edit import CreateView
from django.urls import reverse_lazy
from django.http import HttpResponse, HttpResponseNotAllowed, JsonResponse
from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.views import LoginView
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.auth.decorators import login_required
from django.utils import timezone
from django.contrib.auth import views as auth_views
from django.contrib.auth.views import LoginView

from app import models
from app.government_access import (
    has_area_access,
    has_land_area_access,
    has_workflow_area_access,
    scope_queryset_by_area,
    scope_land_related_queryset,
    scope_workflow_queryset_by_area,
)


logger = logging.getLogger(__name__)


class SuperuserRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Temporary protection until full RBAC is implemented."""

    def test_func(self):
        return self.request.user.is_superuser


def user_has_government_role(user, *roles):
    """
    Return True when the authenticated user is a superuser or
    belongs to at least one of the supplied government roles.

    Superusers retain full administrative access.
    Normal users must explicitly belong to an authorized group.
    """
    if not user.is_authenticated:
        return False

    if user.is_superuser:
        return True

    return user.groups.filter(
        name__in=roles
    ).exists()


from .forms import SignUpForm
from .utils import (
    web3_is_connected,
    deploy,
    upload_property,
    property_detail,
    verify_wallet_address,
    transfer_property,
)

from .fard_blockchain import (
    verify_fard as verify_fard_on_blockchain,
    calculate_document_hash_hex,
    register_fard,
    revoke_fard,
    recover_fard_revocation,
)

from .fard_pdf import generate_fard_pdf


# =========================================================
# HOME
# =========================================================

class Home(TemplateView):
    template_name = 'index.html'


# =========================================================
# LOGIN
# =========================================================

class CustomLoginView(LoginView):
    template_name = "registration/login.html"
    redirect_authenticated_user = True

    def get_success_url(self):
        from app.portal_views import authorized_portal_for_user

        requested = self.request.POST.get("portal", "")
        portal = authorized_portal_for_user(
            self.request.user,
            requested=requested,
        )

        return {
            "admin": "/portal/admin/",
            "citizen": "/portal/citizen/",
            "patwari": "/portal/patwari/",
            "kanungo": "/portal/kanungo/",
            "tehsildar": "/portal/tehsildar/",
            "government-officer": "/portal/government-officer/",
            "registrar": "/portal/registrar/",
            "fard": "/portal/fard/",
            "auditor": "/portal/auditor/",
            "inspector": "/portal/inspector/",
            "judge": "/portal/judge/",
            "bank": "/portal/bank/",
            "fbr": "/portal/fbr/",
        }.get(portal, "/portal/access-denied/")
class Register(CreateView):
    form_class = SignUpForm
    success_url = reverse_lazy('login')
    template_name = "register.html"

    def get_context_data(self, **kwargs):
        data = super().get_context_data(**kwargs)
        data['web3'] = True
        return data


# =========================================================
# TRANSACTION
# =========================================================

class Transaction(LoginRequiredMixin, TemplateView):
    template_name = 'transaction.html'

    def get_context_data(self, **kwargs):
        context = super(Transaction, self).get_context_data(**kwargs)

        context['transaction'] = models.Property.objects.filter(
            user_id=self.request.user.id
        )

        return context


# =========================================================
# TRANSFER CONTRACT
# =========================================================

class TransferContract(LoginRequiredMixin, TemplateView):
    template_name = 'transfer_contract.html'


# =========================================================
# NEW CONTRACT
# =========================================================

class NewContract(LoginRequiredMixin, TemplateView):
    template_name = 'add.html'

    def get_context_data(self, **kwargs):
        context = super(NewContract, self).get_context_data(**kwargs)

        # context['is_connected'] = w3.isConnected()

        return context

    def post(self, request):
        account = request.POST.get('account')
        private_key = request.POST.get('p_key')
        value = request.POST.get('value')
        gas = request.POST.get('gas')
        gas_price = request.POST.get('gas_price')

        try:
            # Blockchain code will be connected later.

            my = models.Property(
                user_id=self.request.user.id,
                account=account,
                private_key=private_key,
                value=value,
                gas=gas,
                gas_price=gas_price
            )

            my.save()

        except Exception as e:
            return render(
                self.request,
                'new_contract.html',
                {
                    'msg': 'error while creating property'
                }
            )

        return redirect(reverse('home'))


# =========================================================
# DASHBOARD
# =========================================================

class Dashboard(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    template_name = 'dash/index.html'

    def test_func(self):
        return user_has_government_role(
            self.request.user,
            "Government Officer",
            "Land Registrar",
            "Fard Officer",
            "Auditor",
            "Patwari",
            "Kanungo",
            "Tehsildar",
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        # Existing application statistics
        total_users = models.User.objects.count()
        total_land = models.Land.objects.count()
        verified_land = models.Land.objects.filter(verfy=True).count()
        transferred = models.Transfer.objects.count()

        verified_land_percent = (
            round((verified_land / total_land) * 100)
            if total_land
            else 0
        )

        # Government land-record statistics
        official_land_records = models.OfficialLandRecord.objects.count()
        government_verified_records = (
            models.OfficialLandRecord.objects
            .filter(government_verified=True)
            .count()
        )

        government_parcels = models.GovernmentLandParcel.objects.count()

        current_ownerships = (
            models.GovernmentParcelOwnership.objects
            .filter(is_current=True)
            .count()
        )

        administrative_areas = models.AdministrativeArea.objects.count()

        workflow_cases = models.GovernmentWorkflowCase.objects.count()
        workflow_pending = models.GovernmentWorkflowCase.objects.filter(
            status="in_review"
        ).count()
        workflow_returned = models.GovernmentWorkflowCase.objects.filter(
            status="returned"
        ).count()

        fard_requests = models.FardRequest.objects.count()
        fards = models.Fard.objects.count()
        fard_audit_logs = models.FardAuditLog.objects.count()

        context.update({
            # Existing statistics
            "total_users": total_users,
            "total_land": total_land,
            "verified_land": verified_land,
            "verified_land_percent": verified_land_percent,
            "transferred": transferred,

            # Government statistics
            "official_land_records": official_land_records,
            "government_verified_records": government_verified_records,
            "government_parcels": government_parcels,
            "current_ownerships": current_ownerships,
            "administrative_areas": administrative_areas,
            "fard_requests": fard_requests,
            "fards": fards,
            "fard_audit_logs": fard_audit_logs,
            "workflow_cases": workflow_cases,
            "workflow_pending": workflow_pending,
            "workflow_returned": workflow_returned,
        })

        return context


# =========================================================
# VERIFY USER
# =========================================================

class VerifyUser(SuperuserRequiredMixin, ListView):
    model = models.User
    template_name = 'dash/verify-user.html'
    context_object_name = 'users'

    def get_queryset(self):
        return self.model.objects.filter(
            is_superuser=False
        ).order_by("-date_joined", "-pk")

    def post(self, request, *args, **kwargs):
        user_id = (request.POST.get("user_id") or "").strip()

        # Accept only positive ASCII numeric user IDs.
        if not user_id or not user_id.isascii() or not user_id.isdecimal():
            messages.error(request, "Invalid user ID.")
            return redirect("verify-user")

        try:
            target_user = self.model.objects.get(
                pk=int(user_id),
                is_superuser=False,
            )
        except (self.model.DoesNotExist, ValueError, OverflowError):
            messages.error(
                request,
                "The requested user could not be found."
            )
            return redirect("verify-user")

        if target_user.is_active:
            messages.info(
                request,
                "This user account is already verified."
            )
            return redirect("verify-user")

        updated = self.model.objects.filter(
            pk=target_user.pk,
            is_superuser=False,
            is_active=False,
        ).update(is_active=True)

        if updated:
            messages.success(
                request,
                "User account successfully verified."
            )
        else:
            messages.info(
                request,
                "This user account is already verified."
            )

        return redirect("verify-user")


# =========================================================
# LAND TRANSFER HISTORY
# =========================================================

class LandTransferHistory(SuperuserRequiredMixin, ListView):
    model = models.Request
    template_name = 'dash/land-transfer-history.html'

    def get_queryset(self):
        return self.model.objects.filter(
            payment=True
        ).order_by("-created_at")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        context["completed_transfers"] = self.model.objects.filter(
            payment=True,
            inspector_approval=True,
            offer_reject=False
        ).order_by("-created_at")

        context["pending_transfers"] = self.model.objects.filter(
            payment=True,
            offer_accept=True,
            inspector_approval=False,
            offer_reject=False
        ).order_by("-created_at")

        return context


# =========================================================
# VERIFY LAND
# =========================================================


@login_required
def prepare_land_upload(request):
    if request.method != "POST":
        return JsonResponse(
            {"success": False, "error": "POST request required."},
            status=405
        )

    land_id = request.POST.get("land_id")

    if not land_id:
        return JsonResponse(
            {"success": False, "error": "Land ID is required."},
            status=400
        )

    try:
        # Object-level authorization:
        # Only the authenticated owner may verify their own
        # unverified land record.
        land = models.Land.objects.get(
            id=land_id,
            user=request.user,
            verfy=False
        )

        if not land.user.wallet:
            return JsonResponse(
                {"success": False, "error": "Land owner wallet is missing."},
                status=400
            )

        if not land.address:
            return JsonResponse(
                {"success": False, "error": "Land address is missing."},
                status=400
            )

        contract_address = settings.CONTRACT_ADDRESS

        seller_wallet = Web3.to_checksum_address(land.user.wallet)
        contract_checksum = Web3.to_checksum_address(contract_address)

        with open("contract/abi.json", "r") as f:
            abi = json.load(f)

        web3 = Web3(Web3.HTTPProvider(settings.GANACHE_URL))

        if not web3.is_connected():
            return JsonResponse(
                {"success": False, "error": "Cannot connect to Ganache."},
                status=500
            )

        contract = web3.eth.contract(
            address=contract_checksum,
            abi=abi
        )

        calldata = contract.encodeABI(
            "uploadproperty",
            args=[
                land.id,
                seller_wallet,
                land.address
            ]
        )

        return JsonResponse({
            "success": True,
            "land_id": land.id,
            "owner_wallet": seller_wallet,
            "contract_address": contract_checksum,
            "calldata": calldata
        })

    except models.Land.DoesNotExist:
        return JsonResponse(
            {"success": False, "error": "Land not found or already verified."},
            status=404
        )

    except Exception:
        logger.exception(
            "Unexpected error while preparing MetaMask land upload"
        )
        return JsonResponse(
            {
                "success": False,
                "error": "An internal error occurred while preparing the land upload."
            },
            status=500
        )


@login_required
def verify_land_upload(request):
    if request.method != "POST":
        return JsonResponse(
            {"success": False, "error": "POST request required."},
            status=405
        )

    land_id = request.POST.get("land_id")
    tx_hash = request.POST.get("tx_hash")

    if not land_id:
        return JsonResponse(
            {"success": False, "error": "Land ID is required."},
            status=400
        )

    if not tx_hash:
        return JsonResponse(
            {"success": False, "error": "Transaction hash is required."},
            status=400
        )

    try:
        # Object-level authorization:
        # Only the authenticated owner may verify their own
        # unverified land record.
        land = models.Land.objects.get(
            id=land_id,
            user=request.user,
            verfy=False
        )

        owner_wallet = Web3.to_checksum_address(land.user.wallet)
        contract_address = Web3.to_checksum_address(
            settings.CONTRACT_ADDRESS
        )

        web3 = Web3(Web3.HTTPProvider(settings.GANACHE_URL))

        if not web3.is_connected():
            return JsonResponse(
                {"success": False, "error": "Cannot connect to Ganache."},
                status=500
            )

        transaction = web3.eth.get_transaction(tx_hash)

        if not transaction["from"]:
            return JsonResponse(
                {"success": False, "error": "Transaction sender is missing."},
                status=400
            )

        if transaction["from"].lower() != owner_wallet.lower():
            return JsonResponse(
                {
                    "success": False,
                    "error": "Transaction sender does not match land owner wallet."
                },
                status=400
            )

        if not transaction["to"]:
            return JsonResponse(
                {"success": False, "error": "Transaction contract address is missing."},
                status=400
            )

        if transaction["to"].lower() != contract_address.lower():
            return JsonResponse(
                {
                    "success": False,
                    "error": "Transaction was not sent to the land registry contract."
                },
                status=400
            )

        with open("contract/abi.json", "r") as f:
            abi = json.load(f)

        contract = web3.eth.contract(
            address=contract_address,
            abi=abi
        )

        function, decoded = contract.decode_function_input(
            transaction["input"]
        )

        if function.fn_name != "uploadproperty":
            return JsonResponse(
                {"success": False, "error": "Transaction is not a land upload transaction."},
                status=400
            )

        blockchain_land_id = decoded["_prodID"]
        blockchain_owner = decoded["_CurrentOwner"]
        blockchain_address = decoded["_PropertyAddr"]

        if int(blockchain_land_id) != int(land.id):
            return JsonResponse(
                {"success": False, "error": "Blockchain land ID does not match."},
                status=400
            )

        if blockchain_owner.lower() != owner_wallet.lower():
            return JsonResponse(
                {"success": False, "error": "Blockchain owner does not match land owner."},
                status=400
            )

        if blockchain_address != land.address:
            return JsonResponse(
                {"success": False, "error": "Blockchain property address does not match."},
                status=400
            )

        receipt = web3.eth.get_transaction_receipt(tx_hash)

        if receipt["status"] != 1:
            return JsonResponse(
                {"success": False, "error": "Blockchain transaction failed."},
                status=400
            )

        land.verfy = True
        land.contract_id = contract_address
        land.save()

        logger.info(
            "MetaMask land upload verified successfully "
            "land_id=%s",
            land.id,
        )

        return JsonResponse({
            "success": True,
            "tx_hash": tx_hash
        })

    except models.Land.DoesNotExist:
        return JsonResponse(
            {"success": False, "error": "Land not found or already verified."},
            status=404
        )

    except Exception:
        logger.exception(
            "Unexpected error while verifying MetaMask land upload"
        )
        return JsonResponse(
            {
                "success": False,
                "error": "An internal error occurred while verifying the land upload."
            },
            status=500
        )

class VerifyLand(SuperuserRequiredMixin, ListView):
    model = models.Land
    template_name = 'dash/verify-land.html'

    def post(self, request, *args, **kwargs):
        query = request.POST.get("user")

        if not query:
            messages.error(request, "No land was selected.")
            return redirect(reverse('verify-land'))

        try:
            land = self.model.objects.get(id=query)
        except self.model.DoesNotExist:
            messages.error(request, "Land not found.")
            return redirect(reverse('verify-land'))

        # Already verified in Django
        if land.verfy:
            messages.info(request, "This land is already verified.")
            return redirect(reverse('verify-land'))

        contract_address = settings.CONTRACT_ADDRESS

        try:
            # -------------------------------------------------
            # STEP 1: Check blockchain first
            # -------------------------------------------------
            seller_wallet = Web3.to_checksum_address(land.user.wallet)

            blockchain_data = property_detail(
                seller_wallet,
                contract_address,
                land.id
            )

            blockchain_address = blockchain_data[0]
            blockchain_owner = blockchain_data[1]

            logger.info(
                "Blockchain pre-check completed land_id=%s",
                land.id,
            )

            # -------------------------------------------------
            # STEP 2: Property already exists on blockchain
            # -------------------------------------------------
            zero_address = "0x0000000000000000000000000000000000000000"

            if blockchain_owner.lower() != zero_address.lower():

                # Same owner -> synchronize Django instead of
                # sending another blockchain transaction
                if blockchain_owner.lower() == land.user.wallet.lower():

                    land.verfy = True
                    land.contract_id = contract_address
                    land.save()

                    messages.success(
                        request,
                        "Land was already verified on the blockchain. Django record has been synchronized."
                    )

                    logger.info(
                        "Existing blockchain land synchronized with Django "
                        "land_id=%s",
                        land.id,
                    )

                    return redirect(reverse('verify-land'))

                # Different owner -> do NOT overwrite blockchain data
                messages.error(
                    request,
                    "This land ID already exists on the blockchain with a different owner."
                )

                logger.warning(
                    "Blockchain owner conflict for land_id=%s",
                    land.id,
                )

                return redirect(reverse('verify-land'))

            # -------------------------------------------------
            # STEP 3: Property does not exist
            # Send new blockchain transaction
            # -------------------------------------------------
            logger.info(
                "Land not found on blockchain; sending registration transaction "
                "land_id=%s",
                land.id,
            )

            result = upload_property(
                seller_wallet,
                contract_address,
                settings.GANACHE_PRIVATE_KEY,
                land.id,
                land.address
            )

            if isinstance(result, Exception):
                logger.error(
                    "Blockchain land upload failed land_id=%s result_type=%s",
                    land.id,
                    type(result).__name__,
                )

                messages.error(
                    request,
                    "Blockchain upload failed. Please try again."
                )

                return redirect(reverse('verify-land'))

            # -------------------------------------------------
            # STEP 4: Check transaction status
            # -------------------------------------------------
            if result["status"] != 1:
                messages.error(
                    request,
                    "Blockchain transaction failed."
                )

                logger.error(
                    "Blockchain land transaction failed land_id=%s status=%s",
                    land.id,
                    result["status"],
                )

                return redirect(reverse('verify-land'))

            # -------------------------------------------------
            # STEP 5: Blockchain successful -> update Django
            # -------------------------------------------------
            land.verfy = True
            land.contract_id = contract_address
            land.save()

            tx_hash = result["transactionHash"].hex()

            messages.success(
                request,
                f"Land verified successfully. Transaction: {tx_hash}"
            )

            logger.info(
                "Blockchain land upload successful land_id=%s",
                land.id,
            )

        except Exception:
            logger.exception(
                "Unexpected error during blockchain land verification"
            )
            messages.error(
                request,
                "An internal error occurred during blockchain verification."
            )

        return redirect(reverse('verify-land')) 


# =========================================================
# LAND TRANSFER
# =========================================================

class LandTransfer(SuperuserRequiredMixin, ListView):
    template_name = 'dash/land-transfer.html'
    model = models.Request

    def get_queryset(self):
        return self.model.objects.filter(
            payment=True,
            inspector_approval=False,
            offer_accept=True
        )

    def post(self, request, *args, **kwargs):
        return HttpResponseNotAllowed(["GET"])


# =========================================================
# META MASK OWNERSHIP TRANSFER
# =========================================================


def _active_transfer_restriction_for_land(land):
    """
    Return a currently effective, verified court order that blocks
    transfer of this application Land record, or None.

    This is an application-layer guard. It does not freeze the
    Solidity contract or reverse an already-mined blockchain transfer.
    """
    today = timezone.localdate()

    return (
        models.LandCourtOrder.objects
        .filter(
            Q(court_case__land_id=land.pk)
            | Q(court_case__parcel__application_land_id=land.pk),
            status="active",
            is_verified=True,
            blocks_transfer=True,
        )
        .exclude(order_type="release")
        .filter(
            Q(effective_from__isnull=True)
            | Q(effective_from__lte=today)
        )
        .filter(
            Q(effective_until__isnull=True)
            | Q(effective_until__gte=today)
        )
        .select_related("court_case")
        .order_by("-created_at")
        .first()
    )


@login_required
def prepare_land_transfer(request):

    if request.method != "POST":
        return JsonResponse(
            {
                "success": False,
                "error": "POST request required."
            },
            status=405
        )

    request_id = request.POST.get("request_id")

    if not request_id:
        return JsonResponse(
            {
                "success": False,
                "error": "Request ID is required."
            },
            status=400
        )

    try:

        land_request = models.Request.objects.select_related(
            'land',
            'land__user',
            'sender'
        ).get(
            id=request_id,
            land__user=request.user,
            payment=True,
            offer_accept=True,
            inspector_approval=False
        )

        land = land_request.land

        official_record = models.OfficialLandRecord.objects.filter(
            land_id=land.pk
        ).first()

        if official_record and official_record.status != "active":
            return JsonResponse(
                {
                    "success": False,
                    "error": (
                        "Transfer is blocked because the linked official "
                        "land record is not active."
                    ),
                },
                status=403,
            )

        if official_record and not official_record.government_verified:
            return JsonResponse(
                {
                    "success": False,
                    "error": (
                        "Transfer is blocked because the linked official "
                        "land record has not been government-verified."
                    ),
                },
                status=403,
            )

        restriction = _active_transfer_restriction_for_land(land)
        if restriction:
            logger.warning(
                "Land transfer preparation blocked by court order "
                "land_id=%s case=%s order=%s user_id=%s",
                land.id,
                restriction.court_case.case_number,
                restriction.order_number,
                request.user.id,
            )
            return JsonResponse(
                {
                    "success": False,
                    "error": (
                        "Transfer blocked by a verified active court order. "
                        "Contact the authorized land-records office."
                    ),
                    "court_case": restriction.court_case.case_number,
                    "court_order": restriction.order_number,
                },
                status=403,
            )

        from app.nadra_mock import identity_missing
        _who = identity_missing(land_request)
        if _who:
            return JsonResponse(
                {
                    "success": False,
                    "error": "NADRA verification pending for the " + _who +
                             ". Complete it under Identity Verification.",
                },
                status=403,
            )

        from app.mortgage import active_mortgage
        _m = active_mortgage(land)
        if _m:
            return JsonResponse(
                {
                    "success": False,
                    "error": "Property is mortgaged to " + _m.bank_name +
                             ". The bank must issue an NOC first.",
                },
                status=403,
            )

        from app.tax import validate_transfer_tax
        _tax_result = validate_transfer_tax(land_request)
        if not _tax_result["ok"]:
            _payload = {
                "success": False,
                "error": _tax_result["error"],
            }
            if _tax_result.get("psid"):
                _payload["psid"] = _tax_result["psid"]

            return JsonResponse(
                _payload,
                status=_tax_result["status"],
            )

        seller_wallet = land.user.wallet
        buyer_wallet = land_request.sender.wallet
        contract_address = land.contract_id

        if not seller_wallet:
            return JsonResponse(
                {
                    "success": False,
                    "error": "Seller wallet is missing."
                },
                status=400
            )

        if not buyer_wallet:
            return JsonResponse(
                {
                    "success": False,
                    "error": "Buyer wallet is missing."
                },
                status=400
            )

        if not contract_address:
            return JsonResponse(
                {
                    "success": False,
                    "error": "Land has no blockchain contract address."
                },
                status=400
            )

        if seller_wallet.lower() == buyer_wallet.lower():
            return JsonResponse(
                {
                    "success": False,
                    "error": "Buyer is already the owner."
                },
                status=400
            )

        _extra = {}
        from app import escrow as _esc
        if _esc.enabled():
            _extra["calldata"] = _esc.confirm_calldata(land)

        return JsonResponse(
            {
                "success": True,
                "request_id": land_request.id,
                "land_id": land.id,
                "seller_wallet": seller_wallet,
                "buyer_wallet": buyer_wallet,
                "contract_address": contract_address,
                **_extra
            }
        )

    except models.Request.DoesNotExist:

        return JsonResponse(
            {
                "success": False,
                "error": "Transfer request not found."
            },
            status=404
        )

    except Exception:

        logger.exception(
            "Unexpected error while preparing MetaMask land transfer"
        )

        return JsonResponse(
            {
                "success": False,
                "error": "An internal error occurred while preparing the land transfer."
            },
            status=500
        )
# =========================================================
# VERIFY META MASK OWNERSHIP TRANSFER
# =========================================================

def _final_transfer_compliance_error(land_request, land):
    """Return a compliance error before Django ownership is finalized."""
    from app.tax import validate_transfer_tax

    tax_result = validate_transfer_tax(land_request)
    if not tax_result.get("ok"):
        return tax_result.get("error") or "Final tax validation failed."

    active_mortgage = models.Mortgage.objects.filter(
        land=land,
        status="active",
    ).first()

    if active_mortgage:
        return "An active mortgage was found."

    active_restriction = _active_transfer_restriction_for_land(land)
    if active_restriction:
        return (
            "An active court restriction was found "
            "(case: {0}, order: {1})."
        ).format(
            active_restriction.court_case.case_number,
            active_restriction.order_number,
        )

    # This helper is called inside the finalization transaction.
    # Keep the official record locked until ownership and status commit.
    official_record = models.OfficialLandRecord.objects.select_for_update().filter(
        land_id=land.pk
    ).first()

    if official_record:
        if official_record.status != "active":
            return (
                "The linked official land record is no longer active "
                "(current status: {})."
            ).format(official_record.status)

        if not official_record.government_verified:
            return (
                "The linked official land record is not government-verified."
            )

    return None



def _record_blockchain_reconciliation_incident(
    land_request,
    land,
    previous_owner,
    intended_new_owner,
    transaction_hash,
    contract_address,
    chain_id,
    block_number,
    block_hash,
    previous_owner_wallet,
    intended_new_owner_wallet,
    reason_type,
    failure_reason,
):
    """
    Persist verified on-chain transfer evidence when Django finalization
    is blocked. Incident and creation event are committed together.
    Existing transaction evidence is never overwritten.
    """
    transaction_hash = transaction_hash.lower()
    block_hash = (block_hash or "").lower()

    evidence = {
        "request_id": land_request.pk,
        "land_id": land.pk,
        "previous_owner_id": previous_owner.pk,
        "intended_new_owner_id": intended_new_owner.pk,
        "contract_address": contract_address,
        "chain_id": int(chain_id),
        "block_number": int(block_number),
        "block_hash": block_hash,
        "previous_owner_wallet": previous_owner_wallet,
        "intended_new_owner_wallet": intended_new_owner_wallet,
    }

    with transaction.atomic():
        incident, created = (
            models.BlockchainReconciliationIncident.objects.get_or_create(
                transaction_hash=transaction_hash,
                defaults={
                    **evidence,
                    "reason_type": reason_type,
                    "failure_reason": failure_reason,
                },
            )
        )

        if not created:
            existing_evidence = {
                "request_id": incident.request_id,
                "land_id": incident.land_id,
                "previous_owner_id": incident.previous_owner_id,
                "intended_new_owner_id": incident.intended_new_owner_id,
                "contract_address": incident.contract_address,
                "chain_id": incident.chain_id,
                "block_number": incident.block_number,
                "block_hash": incident.block_hash.lower(),
                "previous_owner_wallet": incident.previous_owner_wallet,
                "intended_new_owner_wallet": incident.intended_new_owner_wallet,
            }

            for field, expected_value in evidence.items():
                actual_value = existing_evidence[field]

                if field in (
                    "contract_address",
                    "previous_owner_wallet",
                    "intended_new_owner_wallet",
                ):
                    matches = (
                        str(actual_value).lower()
                        == str(expected_value).lower()
                    )
                else:
                    matches = actual_value == expected_value

                if not matches:
                    raise ValueError(
                        "Conflicting blockchain evidence for transaction "
                        "{} (field: {}).".format(transaction_hash, field)
                    )

            return incident, False

        models.BlockchainReconciliationEvent.objects.create(
            incident=incident,
            actor=previous_owner,
            actor_role="property_owner",
            action="created",
            previous_status="",
            new_status="pending",
            remarks=failure_reason,
            reference=transaction_hash,
        )

    return incident, True


@login_required
def verify_land_transfer(request):

    if request.method != "POST":
        return JsonResponse(
            {
                "success": False,
                "error": "POST request required."
            },
            status=405
        )

    request_id = request.POST.get("request_id")
    tx_hash = request.POST.get("tx_hash")

    if not request_id:
        return JsonResponse(
            {
                "success": False,
                "error": "Request ID is required."
            },
            status=400
        )

    if not tx_hash:
        return JsonResponse(
            {
                "success": False,
                "error": "Transaction hash is required."
            },
            status=400
        )

    # =================================================
    # VALIDATE TRANSACTION HASH FORMAT
    # =================================================

    if (
        not isinstance(tx_hash, str)
        or len(tx_hash) != 66
        or not tx_hash.startswith("0x")
    ):
        return JsonResponse(
            {
                "success": False,
                "error": "Invalid transaction hash format."
            },
            status=400
        )

    try:
        int(tx_hash[2:], 16)
    except ValueError:
        return JsonResponse(
            {
                "success": False,
                "error": "Invalid transaction hash format."
            },
            status=400
        )

    try:

        land_request = models.Request.objects.select_related(
            'land',
            'land__user',
            'sender'
        ).get(
            id=request_id,
            land__user=request.user,
            payment=True,
            offer_accept=True,
            inspector_approval=False
        )

        land = land_request.land

        from app.nadra_mock import identity_missing
        _ta = models.TaxAssessment.objects.filter(request=land_request).first()
        if _ta is not None and not _ta.paid:
            logger.error(
                "Transfer verified on chain with UNPAID tax PSID=%s "
                "request_id=%s tx_hash=%s; manual reconciliation needed",
                _ta.psid, land_request.id, tx_hash,
            )


        seller_wallet = land.user.wallet
        buyer_wallet = land_request.sender.wallet
        contract_address = land.contract_id

        if not seller_wallet:
            return JsonResponse(
                {
                    "success": False,
                    "error": "Seller wallet is missing."
                },
                status=400
            )

        if not buyer_wallet:
            return JsonResponse(
                {
                    "success": False,
                    "error": "Buyer wallet is missing."
                },
                status=400
            )

        if not contract_address:
            return JsonResponse(
                {
                    "success": False,
                    "error": "Land contract address is missing."
                },
                status=400
            )

        # =================================================
        # VALIDATE BLOCKCHAIN ADDRESS FORMAT
        # =================================================

        if not Web3.is_address(seller_wallet):
            return JsonResponse(
                {
                    "success": False,
                    "error": "Seller wallet address is invalid."
                },
                status=400
            )

        if not Web3.is_address(buyer_wallet):
            return JsonResponse(
                {
                    "success": False,
                    "error": "Buyer wallet address is invalid."
                },
                status=400
            )

        if not Web3.is_address(contract_address):
            return JsonResponse(
                {
                    "success": False,
                    "error": "Land contract address is invalid."
                },
                status=400
            )

        # =================================================
        # NORMALIZE BLOCKCHAIN ADDRESSES
        # =================================================

        seller_wallet = Web3.to_checksum_address(
            seller_wallet
        )

        buyer_wallet = Web3.to_checksum_address(
            buyer_wallet
        )

        contract_address = Web3.to_checksum_address(
            contract_address
        )

        web3 = Web3(
            Web3.HTTPProvider(settings.GANACHE_URL)
        )

        if not web3.is_connected():
            return JsonResponse(
                {
                    "success": False,
                    "error": "Cannot connect to Ganache."
                },
                status=500
            )

        # =================================================
        # VERIFY EXPECTED BLOCKCHAIN NETWORK
        # =================================================

        actual_chain_id = web3.eth.chain_id

        if actual_chain_id != settings.EXPECTED_CHAIN_ID:
            return JsonResponse(
                {
                    "success": False,
                    "error": "Unexpected blockchain network."
                },
                status=400
            )

        try:
            chain_tx = web3.eth.get_transaction(tx_hash)
        except TransactionNotFound:
            return JsonResponse(
                {
                    "success": False,
                    "error": "Blockchain transaction was not found."
                },
                status=404
            )

        # =================================================
        # VERIFY TRANSACTION SENDER
        # =================================================

        if chain_tx["from"].lower() != seller_wallet.lower():
            return JsonResponse(
                {
                    "success": False,
                    "error": "Transaction sender does not match current land owner."
                },
                status=400
            )

        # =================================================
        # VERIFY CONTRACT
        # =================================================

        if not chain_tx["to"]:
            return JsonResponse(
                {
                    "success": False,
                    "error": "Transaction has no contract recipient."
                },
                status=400
            )

        if chain_tx["to"].lower() != contract_address.lower():
            return JsonResponse(
                {
                    "success": False,
                    "error": "Transaction was not sent to the land registry contract."
                },
                status=400
            )

        # =================================================
        # LOAD CONTRACT
        # =================================================

        with open(
            "contract/abi.json",
            "r"
        ) as f:

            abi = json.load(f)

        contract = web3.eth.contract(
            address=web3.to_checksum_address(contract_address),
            abi=abi
        )

        # =================================================
        # VERIFY FUNCTION + PARAMETERS
        # =================================================

        function, decoded = contract.decode_function_input(
            chain_tx["input"]
        )

        if function.fn_name not in ("transfer", "confirmTransfer"):
            return JsonResponse(
                {
                    "success": False,
                    "error": "Transaction is not a land transfer transaction."
                },
                status=400
            )

        blockchain_land_id = decoded["_prodID"]
        blockchain_new_owner = decoded.get("_NewOwner", buyer_wallet)

        if int(blockchain_land_id) != int(land.id):
            return JsonResponse(
                {
                    "success": False,
                    "error": "Blockchain land ID does not match the requested land."
                },
                status=400
            )

        if blockchain_new_owner.lower() != buyer_wallet.lower():
            return JsonResponse(
                {
                    "success": False,
                    "error": "Blockchain new owner does not match buyer wallet."
                },
                status=400
            )

        # =================================================
        # VERIFY TRANSACTION RECEIPT
        # =================================================

        try:
            receipt = web3.eth.get_transaction_receipt(
                tx_hash
            )
        except TransactionNotFound:
            return JsonResponse(
                {
                    "success": False,
                    "error": "Blockchain transaction receipt was not found."
                },
                status=404
            )

        if receipt is None:
            return JsonResponse(
                {
                    "success": False,
                    "error": "Blockchain transaction receipt is not available."
                },
                status=400
            )

        if receipt["status"] != 1:
            return JsonResponse(
                {
                    "success": False,
                    "error": "Blockchain transfer transaction failed."
                },
                status=400
            )

        if receipt.get("blockNumber") is None:
            return JsonResponse(
                {
                    "success": False,
                    "error": "Blockchain transaction has not been mined."
                },
                status=400
            )

        # =================================================
        # VERIFY RECEIPT TRANSACTION HASH
        # =================================================

        receipt_tx_hash = receipt.get("transactionHash")

        if not receipt_tx_hash:
            return JsonResponse(
                {
                    "success": False,
                    "error": "Blockchain receipt transaction hash is missing."
                },
                status=400
            )

        if receipt_tx_hash.hex().lower() != tx_hash.lower():
            return JsonResponse(
                {
                    "success": False,
                    "error": "Blockchain receipt does not match the submitted transaction."
                },
                status=400
            )

        raw_block_hash = receipt.get("blockHash")
        if raw_block_hash:
            receipt_block_hash = (
                raw_block_hash.hex()
                if hasattr(raw_block_hash, "hex")
                else str(raw_block_hash)
            )
            if not receipt_block_hash.startswith("0x"):
                receipt_block_hash = "0x" + receipt_block_hash
        else:
            receipt_block_hash = ""

        # =================================================
        # VERIFY BLOCKCHAIN CURRENT OWNER
        # =================================================

        property_data = contract.functions.propertydetail(
            land.id
        ).call()

        blockchain_current_owner = property_data[1]

        if blockchain_current_owner.lower() != buyer_wallet.lower():
            return JsonResponse(
                {
                    "success": False,
                    "error": "Blockchain owner was not updated to the buyer."
                },
                status=400
            )

        # =================================================
        # REPLAY PROTECTION
        # =================================================

        existing_history = models.LandTransferHistory.objects.filter(
            transaction_hash=tx_hash
        ).first()

        if existing_history:
            return JsonResponse(
                {
                    "success": False,
                    "error": "This blockchain transaction has already been processed."
                },
                status=409
            )

        existing_completed_transfer = models.Request.objects.filter(
            land_id=land.id,
            inspector_approval=True
        ).exclude(
            id=land_request.id
        ).exists()

        if existing_completed_transfer:
            return JsonResponse(
                {
                    "success": False,
                    "error": "This land transfer has already been completed."
                },
                status=409
            )

        # =================================================
        # UPDATE DJANGO ONLY AFTER BLOCKCHAIN SUCCESS
        # =================================================

        # Keep the ownership history and Django ownership update
        # in one locked database transaction.
        with transaction.atomic():

            locked_request = models.Request.objects.select_for_update().select_related(
                'land',
                'land__user',
                'sender'
            ).get(
                id=land_request.id,
                land__user=request.user,
                payment=True,
                offer_accept=True,
                inspector_approval=False
            )

            locked_land = models.Land.objects.select_for_update().get(
                id=locked_request.land_id,
                user_id=request.user.id
            )

            # Re-check compliance while the land row is locked.
            # Blockchain execution has already happened; failures require
            # authorized chain/database reconciliation.
            compliance_error = _final_transfer_compliance_error(
                locked_request,
                locked_land,
            )

            if compliance_error:
                _record_blockchain_reconciliation_incident(
                    land_request=locked_request,
                    land=locked_land,
                    previous_owner=request.user,
                    intended_new_owner=locked_request.sender,
                    transaction_hash=tx_hash,
                    contract_address=contract_address,
                    chain_id=actual_chain_id,
                    block_number=receipt["blockNumber"],
                    block_hash=receipt_block_hash,
                    previous_owner_wallet=seller_wallet,
                    intended_new_owner_wallet=buyer_wallet,
                    reason_type="compliance",
                    failure_reason=compliance_error,
                )
                logger.error(
                    "BLOCKCHAIN/DATABASE RECONCILIATION REQUIRED: "
                    "final compliance check failed request_id=%s "
                    "land_id=%s tx_hash=%s reason=%s",
                    locked_request.id,
                    locked_land.id,
                    tx_hash,
                    compliance_error,
                )
                return JsonResponse(
                    {
                        "success": False,
                        "error": (
                            "Final compliance validation failed after the "
                            "blockchain transaction executed. Do not retry. "
                            "Authorized manual reconciliation is required. "
                            + compliance_error
                        ),
                    },
                    status=409,
                )

            # Re-check replay state while the rows are locked.
            if models.LandTransferHistory.objects.filter(
                transaction_hash=tx_hash
            ).exists():
                return JsonResponse(
                    {
                        "success": False,
                        "error": "This blockchain transaction has already been processed."
                    },
                    status=409
                )

            if models.Request.objects.filter(
                land_id=locked_land.id,
                inspector_approval=True
            ).exclude(
                id=locked_request.id
            ).exists():
                return JsonResponse(
                    {
                        "success": False,
                        "error": "This land transfer has already been completed."
                    },
                    status=409
                )

            # Re-check identity while database rows are locked,
            # immediately before changing Django ownership.
            missing_role = identity_missing(locked_request)
            if missing_role:
                identity_failure_reason = (
                    "Identity verification is incomplete for the {}."
                ).format(missing_role)
                _record_blockchain_reconciliation_incident(
                    land_request=locked_request,
                    land=locked_land,
                    previous_owner=request.user,
                    intended_new_owner=locked_request.sender,
                    transaction_hash=tx_hash,
                    contract_address=contract_address,
                    chain_id=actual_chain_id,
                    block_number=receipt["blockNumber"],
                    block_hash=receipt_block_hash,
                    previous_owner_wallet=seller_wallet,
                    intended_new_owner_wallet=buyer_wallet,
                    reason_type="identity",
                    failure_reason=identity_failure_reason,
                )
                logger.error(
                    "Identity verification changed/missing before ownership "
                    "finalization; manual reconciliation may be required. "
                    "request_id=%s role=%s tx_hash=%s",
                    locked_request.id, missing_role, tx_hash,
                )
                return JsonResponse(
                    {
                        "success": False,
                        "error": (
                            "Identity verification is incomplete for the "
                            + missing_role
                            + ". The blockchain transaction may already have "
                            "executed. Do not retry it; authorized manual "
                            "reconciliation is required."
                        ),
                    },
                    status=409,
                )

            official_record = models.OfficialLandRecord.objects.select_for_update().filter(
                land_id=locked_land.pk
            ).first()

            if official_record and (
                official_record.status != "active"
                or not official_record.government_verified
            ):
                failure_reason = (
                    "The linked official land record became ineligible "
                    "before Django ownership finalization."
                )
                _record_blockchain_reconciliation_incident(
                    land_request=locked_request,
                    land=locked_land,
                    previous_owner=request.user,
                    intended_new_owner=locked_request.sender,
                    transaction_hash=tx_hash,
                    contract_address=contract_address,
                    chain_id=actual_chain_id,
                    block_number=receipt["blockNumber"],
                    block_hash=receipt_block_hash,
                    previous_owner_wallet=seller_wallet,
                    intended_new_owner_wallet=buyer_wallet,
                    reason_type="compliance",
                    failure_reason=failure_reason,
                )
                return JsonResponse(
                    {
                        "success": False,
                        "error": (
                            "The official land record is no longer eligible "
                            "for transfer. The blockchain transaction may "
                            "already have executed. Do not retry; authorized "
                            "manual reconciliation is required."
                        ),
                    },
                    status=409,
                )

            previous_owner_id = locked_land.user_id
            new_owner_id = locked_request.sender_id

            models.LandTransferHistory.objects.create(
                land=locked_land,
                previous_owner_id=previous_owner_id,
                new_owner_id=new_owner_id,
                transaction_hash=tx_hash,
                contract_address=contract_address
            )

            locked_land.user_id = new_owner_id
            locked_land.for_sell = False
            locked_land.save(
                update_fields=[
                    'user',
                    'for_sell',
                    'updated_at'
                ]
            )

            if official_record:
                previous_status = official_record.status
                official_record.status = "transferred"
                official_record.save(update_fields=["status", "updated_at"])

                models.OfficialLandRecordAuditLog.objects.create(
                    record=official_record,
                    action="status_changed",
                    performed_by=request.user,
                    reason=(
                        "Official record automatically marked transferred "
                        "after verified blockchain ownership transfer. "
                        "Transaction: {}"
                    ).format(tx_hash),
                    previous_status=previous_status,
                    new_status="transferred",
                    source_reference=official_record.source_reference,
                )

            locked_request.inspector_approval = True
            locked_request.transfer_tx_hash = tx_hash
            locked_request.save(
                update_fields=[
                    'inspector_approval',
                    'transfer_tx_hash',
                    'updated_at'
                ]
            )

            # Use the locked objects for the final log/response.
            land = locked_land
            land_request = locked_request

        # =================================================
        # REJECT OTHER REQUESTS
        # =================================================

        models.Request.objects.filter(
            land_id=land.id,
            inspector_approval=False,
            offer_reject=False
        ).exclude(
            id=land_request.id
        ).update(
            offer_reject=True,
            status=True
        )

        logger.info(
            "MetaMask land transfer verified successfully "
            "request_id=%s land_id=%s",
            land_request.id,
            land.id,
        )

        return JsonResponse(
            {
                "success": True,
                "tx_hash": tx_hash
            }
        )

    except models.Request.DoesNotExist:

        return JsonResponse(
            {
                "success": False,
                "error": "Transfer request not found."
            },
            status=404
        )

    except Exception:

        logger.exception(
            "Unexpected error while verifying MetaMask land transfer"
        )

        return JsonResponse(
            {
                "success": False,
                "error": "An internal error occurred while verifying the land transfer."
            },
            status=500
        )

# =========================================================
# USER DASHBOARD
# =========================================================

class UserDashboard(LoginRequiredMixin, TemplateView):
    template_name = 'user/index.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user

        # Only count records belonging to the logged-in citizen.
        owned_lands = models.Land.objects.filter(user=user)

        context["total_lands"] = owned_lands.count()
        context["verified_lands"] = owned_lands.filter(verfy=True).count()
        context["pending_lands"] = owned_lands.filter(verfy=False).count()

        # Only verified properties offered for sale by other users.
        context["marketplace_lands"] = models.Land.objects.filter(
            verfy=True,
            for_sell=True
        ).exclude(user=user).count()

        context["sent_requests_count"] = models.Request.objects.filter(
            sender=user
        ).count()

        context["received_requests_count"] = models.Request.objects.filter(
            land__user=user,
            status=False
        ).count()

        return context



# =========================================================
# CITIZEN PROFILE MANAGEMENT
# =========================================================

@login_required
def user_profile_update(request):
    from .forms import UserProfileForm

    if request.method == "POST":
        form = UserProfileForm(
            request.POST,
            instance=request.user,
        )

        if form.is_valid():
            form.save()
            messages.success(
                request,
                "Your profile has been updated successfully."
            )
            return redirect("user-profile")
    else:
        form = UserProfileForm(instance=request.user)

    return render(
        request,
        "user/profile.html",
        {"form": form},
    )



# =========================================================
# ADD LAND
# =========================================================

class UserAddLand(LoginRequiredMixin, TemplateView):
    template_name = "user/add-land.html"
    MAX_DOCUMENT_SIZE = 10 * 1024 * 1024
    ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}
    MAX_BOUNDARY_JSON_SIZE = 1024 * 1024
    MAX_BOUNDARY_VERTICES = 5000

    @staticmethod
    def _orientation(a, b, c):
        """Return the signed orientation of three longitude/latitude points."""
        return (
            (b[0] - a[0]) * (c[1] - a[1])
            - (b[1] - a[1]) * (c[0] - a[0])
        )

    @classmethod
    def _point_on_segment(cls, point, a, b):
        return (
            cls._orientation(a, b, point) == 0
            and min(a[0], b[0]) <= point[0] <= max(a[0], b[0])
            and min(a[1], b[1]) <= point[1] <= max(a[1], b[1])
        )

    @classmethod
    def _segments_intersect(cls, a, b, c, d):
        o1 = cls._orientation(a, b, c)
        o2 = cls._orientation(a, b, d)
        o3 = cls._orientation(c, d, a)
        o4 = cls._orientation(c, d, b)

        if ((o1 > 0 and o2 < 0) or (o1 < 0 and o2 > 0)) and (
            (o3 > 0 and o4 < 0) or (o3 < 0 and o4 > 0)
        ):
            return True

        return (
            (o1 == 0 and cls._point_on_segment(c, a, b))
            or (o2 == 0 and cls._point_on_segment(d, a, b))
            or (o3 == 0 and cls._point_on_segment(a, c, d))
            or (o4 == 0 and cls._point_on_segment(b, c, d))
        )

    @classmethod
    def _point_in_ring(cls, point, ring):
        """Return True for points inside or on the polygon boundary."""
        inside = False

        for index in range(len(ring) - 1):
            a = ring[index]
            b = ring[index + 1]

            if cls._point_on_segment(point, a, b):
                return True

            if (a[1] > point[1]) != (b[1] > point[1]):
                crossing_x = (
                    a[0]
                    + (point[1] - a[1])
                    * (b[0] - a[0])
                    / (b[1] - a[1])
                )
                if point[0] < crossing_x:
                    inside = not inside

        return inside

    @classmethod
    def _validate_polygon_ring(cls, ring):
        """Validate a single closed, non-degenerate, non-self-intersecting ring."""
        points = []

        for point in ring:
            if (
                not isinstance(point, list)
                or len(point) != 2
                or any(
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    for value in point
                )
            ):
                raise ValueError(
                    "Boundary points must contain longitude and latitude numbers."
                )

            try:
                lon = Decimal(str(point[0]))
                lat = Decimal(str(point[1]))
            except (InvalidOperation, ValueError):
                raise ValueError("Boundary coordinates must be valid numbers.")

            if not lon.is_finite() or not lat.is_finite():
                raise ValueError("Boundary coordinates must be finite numbers.")

            if not Decimal("-180") <= lon <= Decimal("180"):
                raise ValueError("Boundary longitude is outside valid limits.")

            if not Decimal("-90") <= lat <= Decimal("90"):
                raise ValueError("Boundary latitude is outside valid limits.")

            points.append((lon, lat))

        if points[0] != points[-1]:
            raise ValueError("Each property boundary ring must be closed.")

        if len(set(points[:-1])) < 3:
            raise ValueError(
                "The property boundary needs at least 3 distinct points."
            )

        edge_count = len(points) - 1

        for index in range(edge_count):
            if points[index] == points[index + 1]:
                raise ValueError(
                    "The property boundary contains consecutive duplicate points."
                )

        twice_area = sum(
            points[index][0] * points[index + 1][1]
            - points[index + 1][0] * points[index][1]
            for index in range(edge_count)
        )

        if twice_area == 0:
            raise ValueError(
                "The property boundary must enclose an area greater than zero."
            )

        # Check non-adjacent edges for crossings or touching.
        # Sorting by minimum longitude avoids comparing many distant edges.
        edges = []

        for index in range(edge_count):
            a = points[index]
            b = points[index + 1]
            edges.append((
                min(a[0], b[0]),
                max(a[0], b[0]),
                min(a[1], b[1]),
                max(a[1], b[1]),
                index,
                a,
                b,
            ))

        edges.sort(key=lambda edge: edge[0])

        for position, edge in enumerate(edges):
            min_x, max_x, min_y, max_y, index, a, b = edge

            other_position = position + 1
            while other_position < len(edges):
                other = edges[other_position]
                other_min_x, other_max_x, other_min_y, other_max_y, other_index, c, d = other

                if other_min_x > max_x:
                    break

                other_position += 1

                if (
                    (index - other_index) % edge_count in (1, edge_count - 1)
                ):
                    continue

                if other_max_y < min_y or other_min_y > max_y:
                    continue

                if cls._segments_intersect(a, b, c, d):
                    raise ValueError(
                        "The property boundary must not cross or touch itself."
                    )

        return points

    @classmethod
    def parse_map_submission(cls, latitude_raw, longitude_raw, boundary_raw):
        """Validate optional citizen-submitted map pin and Polygon GeoJSON."""
        latitude = None
        longitude = None
        boundary = None

        latitude_raw = (latitude_raw or "").strip()
        longitude_raw = (longitude_raw or "").strip()
        boundary_raw = (boundary_raw or "").strip()

        if bool(latitude_raw) != bool(longitude_raw):
            raise ValueError(
                "Please provide both the map latitude and longitude."
            )

        if latitude_raw:
            try:
                latitude = Decimal(latitude_raw)
                longitude = Decimal(longitude_raw)
            except (InvalidOperation, ValueError):
                raise ValueError("The map pin coordinates must be valid numbers.")

            if not latitude.is_finite() or not longitude.is_finite():
                raise ValueError("The map pin coordinates must be finite numbers.")

            if not Decimal("-90") <= latitude <= Decimal("90"):
                raise ValueError("Map latitude must be between -90 and 90.")

            if not Decimal("-180") <= longitude <= Decimal("180"):
                raise ValueError("Map longitude must be between -180 and 180.")

            if (
                max(-latitude.as_tuple().exponent, 0) > 7
                or max(-longitude.as_tuple().exponent, 0) > 7
            ):
                raise ValueError("Map coordinates support up to 7 decimal places.")

        if boundary_raw:
            if len(boundary_raw.encode("utf-8")) > cls.MAX_BOUNDARY_JSON_SIZE:
                raise ValueError("The property boundary is too large.")

            try:
                boundary = json.loads(
                    boundary_raw,
                    parse_constant=lambda value: (_ for _ in ()).throw(
                        ValueError("Invalid numeric value.")
                    ),
                )
            except (TypeError, ValueError):
                raise ValueError("The property boundary contains invalid GeoJSON.")

            if not isinstance(boundary, dict) or boundary.get("type") != "Polygon":
                raise ValueError("The property boundary must be a GeoJSON Polygon.")

            rings = boundary.get("coordinates")

            if not isinstance(rings, list) or not rings:
                raise ValueError("The property boundary has no polygon coordinates.")

            # The current Leaflet interface draws one exterior ring only.
            if len(rings) != 1:
                raise ValueError(
                    "Property boundaries must contain one exterior ring. "
                    "Interior holes are not supported by the drawing interface."
                )

            ring = rings[0]

            if not isinstance(ring, list) or len(ring) < 4:
                raise ValueError(
                    "The boundary needs at least 3 points and a closing point."
                )

            if len(ring) > cls.MAX_BOUNDARY_VERTICES:
                raise ValueError("The property boundary contains too many points.")

            validated_ring = cls._validate_polygon_ring(ring)

            if latitude is not None:
                pin = (longitude, latitude)

                if not cls._point_in_ring(pin, validated_ring):
                    raise ValueError(
                        "The map pin must be inside or on the property boundary."
                    )

        return latitude, longitude, boundary

    def post(self, request):
        area_raw = (request.POST.get("area") or "").strip()
        price_raw = (request.POST.get("price") or "").strip()
        address = (request.POST.get("address") or "").strip()
        survey = (request.POST.get("survey") or "").strip()
        area_name = (request.POST.get("area_name") or "").strip()[:150]
        property_type = (request.POST.get("property_type") or "residential").strip()
        if property_type not in ("residential", "commercial", "agricultural"):
            property_type = "residential"
        document = request.FILES.get("document")
        latitude_raw = request.POST.get("latitude", "")
        longitude_raw = request.POST.get("longitude", "")
        boundary_raw = request.POST.get("boundary_geojson", "")

        form_values = {
            "area": area_raw,
            "price": price_raw,
            "address": address,
            "survey": survey,
            "latitude": latitude_raw,
            "longitude": longitude_raw,
            "boundary_geojson": boundary_raw,
        }

        def invalid(message):
            return render(
                request,
                self.template_name,
                {"msg": message, "form_values": form_values},
                status=400,
            )

        try:
            latitude, longitude, boundary = self.parse_map_submission(
                latitude_raw,
                longitude_raw,
                boundary_raw,
            )
        except ValueError as exc:
            return invalid(str(exc))

        # Validate positive whole numbers before touching the database.
        try:
            area = int(area_raw)
            price = int(price_raw)
        except (TypeError, ValueError):
            return invalid("Area and price must be whole numbers.")

        if area <= 0 or price <= 0:
            return invalid("Area and price must both be greater than zero.")

        # Django IntegerField is normally backed by a signed 32-bit integer.
        if area > 2147483647 or price > 2147483647:
            return invalid("Area or price exceeds the supported maximum.")

        if not address:
            return invalid("Please enter the complete property address.")

        if len(address) > 255:
            return invalid("Property address must not exceed 255 characters.")

        if len(survey) > 255:
            return invalid("Survey / plot reference must not exceed 255 characters.")

        if not document:
            return invalid("Please attach a supporting land document.")

        extension = os.path.splitext(document.name)[1].lower()

        if extension not in self.ALLOWED_EXTENSIONS:
            return invalid("Upload a PDF, JPG, JPEG or PNG document only.")

        if document.size <= 0:
            return invalid("The uploaded document is empty.")

        if document.size > self.MAX_DOCUMENT_SIZE:
            return invalid("The document must not exceed 10 MB.")

        # Check file contents, not only the filename or browser MIME type.
        try:
            document.seek(0)

            if extension == ".pdf":
                if document.read(5) != b"%PDF-":
                    return invalid("The uploaded file does not appear to be a valid PDF.")
            else:
                from PIL import Image, UnidentifiedImageError

                document.seek(0)
                with Image.open(document) as uploaded_image:
                    expected_format = {
                        ".jpg": "JPEG",
                        ".jpeg": "JPEG",
                        ".png": "PNG",
                    }[extension]

                    if uploaded_image.format != expected_format:
                        return invalid(
                            "The image content does not match its file extension."
                        )

                    uploaded_image.verify()

        except Exception:
            logger.warning(
                "Invalid property document upload user_id=%s filename=%s",
                request.user.id,
                os.path.basename(document.name),
            )
            return invalid(
                "The uploaded document could not be validated. "
                "Please choose a readable PDF, JPG or PNG file."
            )
        finally:
            document.seek(0)

        try:
            land = models.Land(
                user=request.user,
                area=area,
                address=address,
                price=price,
                survey_no=survey,
                area_name=area_name,
                property_type=property_type,
                document=document,
                latitude=latitude,
                longitude=longitude,
                boundary_geojson=boundary,
            )
            land.save()

        except Exception:
            logger.exception(
                "Unexpected error while creating land record user_id=%s",
                request.user.id,
            )
            return render(
                request,
                self.template_name,
                {
                    "msg": (
                        "The property could not be saved. "
                        "Please check your details and try again."
                    ),
                    "form_values": form_values,
                },
                status=500,
            )

        messages.success(
            request,
            "Property submitted successfully. You can view it under My Properties.",
        )
        return redirect(reverse("my-land"))


# =========================================================
# MY LAND
# =========================================================

class UserMyLand(LoginRequiredMixin, ListView):
    template_name = 'user/my-land.html'
    model = models.Land

    def get_queryset(self):
        # Keep ownership restricted to the logged-in citizen.
        # Unverified properties must remain visible for government submission.
        return (
            self.model.objects
            .filter(user_id=self.request.user.id)
            .select_related(
                "user",
                "official_record",
                "government_parcel",
                "government_workflow",
                "government_workflow__submitted_by",
                "government_workflow__assigned_to",
            )
            .prefetch_related(
                Prefetch(
                    "government_workflow__events",
                    queryset=models.GovernmentWorkflowEvent.objects
                    .select_related("actor")
                    .order_by("created_at", "pk"),
                ),
                Prefetch(
                    "fard_requests",
                    queryset=models.FardRequest.objects
                    .select_related(
                        "applicant",
                        "issued_fard",
                        "issued_fard__owner",
                    )
                    .order_by("-created_at", "-pk"),
                ),
                Prefetch(
                    "fards",
                    queryset=models.Fard.objects
                    .select_related("owner", "request")
                    .order_by("-issue_date", "-pk"),
                ),
            )
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["government_workflow_areas"] = (
            models.AdministrativeArea.objects
            .filter(is_active=True)
            .exclude(area_type="country")
            .select_related("parent")
            .order_by("area_type", "name")
        )
        return context

    def post(self, request, *args, **kwargs):
        land_id = request.POST.get('land_id')
        status = request.POST.get('status')

        if not land_id:
            return redirect(reverse('my-land'))

        if status not in ["0", "1"]:
            return redirect(reverse('my-land'))

        try:
            with transaction.atomic():

                land = self.model.objects.select_for_update().get(
                    id=land_id,
                    user_id=request.user.id,
                    verfy=True
                )

                if status == "1":
                    from app.sale_gate import sale_blockers
                    _b = sale_blockers(land)
                    if _b:
                        messages.error(request, "Cannot list for sale: " + "; ".join(_b))
                        return redirect(reverse('my-land'))
                land.for_sell = (status == "1")

                land.save(
                    update_fields=[
                        'for_sell',
                        'updated_at'
                    ]
                )

        except self.model.DoesNotExist:
            pass

        return redirect(reverse('my-land'))





# =========================================================
# GOVERNMENT LAND VERIFICATION WORKFLOW
# =========================================================

WORKFLOW_ROLE_BY_STAGE = {
    "patwari": ("Patwari", "Government Officer"),
    "kanungo": ("Kanungo",),
    "tehsildar": ("Tehsildar",),
    "registrar": ("Land Registrar",),
}

WORKFLOW_NEXT_STAGE = {
    "patwari": "kanungo",
    "kanungo": "tehsildar",
    "tehsildar": "registrar",
    "registrar": "approved",
}


def workflow_actor_role(user):
    if user.is_superuser:
        return "Administrator"

    role_names = set(user.groups.values_list("name", flat=True))

    for role in (
        "Patwari",
        "Kanungo",
        "Tehsildar",
        "Land Registrar",
        "Inspector",
        "Government Officer",
        "Auditor",
    ):
        if role in role_names:
            return role

    return "Unknown"


def workflow_user_can_review(user, stage, workflow=None):
    """
    Require confirmed jurisdiction, the correct stage role, and area access.
    """
    if not getattr(user, "is_authenticated", False):
        return False

    if workflow is None or not hasattr(workflow, "administrative_area_id"):
        return False

    if not workflow.administrative_area_id:
        return False

    if not workflow.administrative_area_confirmed:
        return False

    if user.is_superuser:
        return True

    allowed_roles = WORKFLOW_ROLE_BY_STAGE.get(stage, ())
    if not allowed_roles:
        return False

    if not user.groups.filter(name__in=allowed_roles).exists():
        return False

    return has_workflow_area_access(
        user,
        workflow,
        roles=allowed_roles,
    )


def workflow_user_can_confirm_area(user, workflow):
    """
    Only an administrator or an assigned Patwari/Government Officer may
    confirm a proposed administrative area.
    """
    if not getattr(user, "is_authenticated", False) or workflow is None:
        return False

    if workflow.status != "in_review":
        return False

    if workflow.administrative_area_confirmed:
        return False

    if not workflow.administrative_area_id:
        return False

    if user.is_superuser:
        return True

    confirm_roles = ("Patwari", "Government Officer")
    if not user.groups.filter(name__in=confirm_roles).exists():
        return False

    return has_workflow_area_access(
        user,
        workflow,
        roles=confirm_roles,
    )


def workflow_user_can_access(user, workflow=None):
    """
    Workflow viewers need an allowed government group and, for a specific
    workflow, an active assignment covering its explicit administrative area.
    """
    if not getattr(user, "is_authenticated", False):
        return False

    if user.is_superuser:
        return True

    view_roles = (
        "Patwari",
        "Kanungo",
        "Tehsildar",
        "Government Officer",
        "Land Registrar",
        "Inspector",
        "Auditor",
    )

    if not user.groups.filter(name__in=view_roles).exists():
        return False

    # The list view performs queryset-level jurisdiction scoping.
    if workflow is None:
        return True

    return has_workflow_area_access(
        user,
        workflow,
        roles=view_roles,
    )


@login_required
def submit_government_workflow(request):
    """
    Citizen submits their existing Land record for staged review.
    This does not create an official ownership record or blockchain transaction.
    """
    if request.method != "POST":
        return redirect("my-land")

    land_id = request.POST.get("land_id", "").strip()
    citizen_remarks = request.POST.get("citizen_remarks", "").strip()
    area_id = request.POST.get("administrative_area", "").strip()

    if not land_id.isdigit():
        messages.error(request, "Please select a valid property.")
        return redirect("my-land")

    if not area_id.isdigit():
        messages.error(
            request,
            "Please select an administrative area for this application.",
        )
        return redirect("my-land")

    try:
        with transaction.atomic():
            land = models.Land.objects.select_for_update().get(
                pk=int(land_id),
                user=request.user,
            )

            proposed_area = models.AdministrativeArea.objects.get(
                pk=int(area_id),
                is_active=True,
            )

            workflow = (
                models.GovernmentWorkflowCase.objects
                .select_for_update()
                .filter(land=land)
                .first()
            )

            if workflow is None:
                application_no = (
                    f"GLR-{land.pk}-"
                    f"{random.randint(100000, 999999)}"
                )

                workflow = models.GovernmentWorkflowCase.objects.create(
                    land=land,
                    application_no=application_no,
                    stage="patwari",
                    status="in_review",
                    submitted_by=request.user,
                    citizen_remarks=citizen_remarks,
                    administrative_area=proposed_area,
                    administrative_area_confirmed=False,
                )

                models.GovernmentWorkflowEvent.objects.create(
                    workflow=workflow,
                    actor=request.user,
                    actor_role="Citizen",
                    action="submitted",
                    from_stage="",
                    to_stage="patwari",
                    remarks=citizen_remarks,
                )

                messages.success(
                    request,
                    f"Application {workflow.application_no} submitted "
                    "for government review.",
                )

            elif workflow.status == "returned":
                previous_stage = workflow.stage

                workflow.stage = "patwari"
                workflow.status = "in_review"
                workflow.submitted_by = request.user
                workflow.citizen_remarks = citizen_remarks
                workflow.administrative_area = proposed_area
                workflow.administrative_area_confirmed = False
                workflow.assigned_to = None
                workflow.reviewed_at = None
                workflow.official_remarks = ""
                workflow.save(update_fields=[
                    "stage",
                    "status",
                    "submitted_by",
                    "citizen_remarks",
                    "administrative_area",
                    "administrative_area_confirmed",
                    "assigned_to",
                    "reviewed_at",
                    "official_remarks",
                    "updated_at",
                ])

                models.GovernmentWorkflowEvent.objects.create(
                    workflow=workflow,
                    actor=request.user,
                    actor_role="Citizen",
                    action="submitted",
                    from_stage=previous_stage,
                    to_stage="patwari",
                    remarks=citizen_remarks or "Resubmitted after correction.",
                )

                messages.success(
                    request,
                    f"Application {workflow.application_no} resubmitted.",
                )

            else:
                messages.warning(
                    request,
                    f"This property already has application "
                    f"{workflow.application_no} "
                    f"({workflow.get_status_display()}).",
                )

    except models.Land.DoesNotExist:
        messages.error(
            request,
            "Property not found, or it does not belong to your account.",
        )
    except models.AdministrativeArea.DoesNotExist:
        messages.error(
            request,
            "The selected administrative area is invalid or inactive.",
        )
    except Exception:
        logger.exception(
            "Government workflow submission failed for user_id=%s land_id=%s",
            request.user.id,
            land_id,
        )
        messages.error(
            request,
            "The application could not be submitted. Please check the server logs.",
        )

    return redirect("my-land")


@login_required
def government_workflow_list(request):
    if not workflow_user_can_access(request.user):
        return HttpResponse("Forbidden", status=403)

    cases = (
        models.GovernmentWorkflowCase.objects
        .select_related("land", "submitted_by", "assigned_to")
        .order_by("-created_at")
    )
    cases = scope_workflow_queryset_by_area(
        cases,
        request.user,
        roles=(
            "Patwari",
            "Kanungo",
            "Tehsildar",
            "Government Officer",
            "Land Registrar",
            "Inspector",
            "Auditor",
        ),
    )

    # Auditors may inspect history, but cannot process workflow stages.
    return render(
        request,
        "dash/workflow-list.html",
        {
            "workflow_cases": cases,
        },
    )


@login_required
def government_workflow_detail(request, pk):
    if not workflow_user_can_access(request.user):
        return HttpResponse("Forbidden", status=403)

    workflow_queryset = (
        models.GovernmentWorkflowCase.objects
        .select_related(
            "land", "submitted_by", "assigned_to", "administrative_area"
        )
        .prefetch_related("events__actor")
    )
    workflow_queryset = scope_workflow_queryset_by_area(
        workflow_queryset,
        request.user,
        roles=(
            "Patwari",
            "Kanungo",
            "Tehsildar",
            "Government Officer",
            "Land Registrar",
            "Inspector",
            "Auditor",
        ),
    )
    workflow = get_object_or_404(workflow_queryset, pk=pk)

    can_confirm_area = (
        workflow.status == "in_review"
        and workflow_user_can_confirm_area(request.user, workflow)
    )
    can_review = (
        workflow.status == "in_review"
        and workflow_user_can_review(request.user, workflow.stage, workflow)
    )

    if request.method == "POST":
        action = request.POST.get("action", "").strip()
        remarks = request.POST.get("remarks", "").strip()

        if action == "confirm_area":
            if not can_confirm_area:
                return HttpResponse(
                    "Not authorized to confirm this administrative area.",
                    status=403,
                )

            with transaction.atomic():
                locked = (
                    models.GovernmentWorkflowCase.objects
                    .select_for_update()
                    .select_related("administrative_area")
                    .get(pk=pk)
                )

                if not workflow_user_can_confirm_area(request.user, locked):
                    return HttpResponse(
                        "Workflow changed or area confirmation is unauthorized.",
                        status=403,
                    )

                current_stage = locked.stage
                area_name = locked.administrative_area.name
                locked.administrative_area_confirmed = True
                locked.save(update_fields=[
                    "administrative_area_confirmed",
                    "updated_at",
                ])

                event_remarks = "Administrative area confirmed: " + area_name
                if remarks:
                    event_remarks += ". Officer remarks: " + remarks

                models.GovernmentWorkflowEvent.objects.create(
                    workflow=locked,
                    actor=request.user,
                    actor_role=workflow_actor_role(request.user),
                    action="area_confirmed",
                    from_stage=current_stage,
                    to_stage=current_stage,
                    remarks=event_remarks,
                )

            messages.success(
                request,
                "Administrative area confirmed and recorded in audit history.",
            )
            return redirect("government-workflow-detail", pk=pk)

        if not can_review:
            return HttpResponse(
                "Not authorized, or the administrative area is unconfirmed.",
                status=403,
            )

        if action not in ("approved", "rejected", "returned", "note"):
            messages.error(request, "Invalid workflow action.")
            return redirect("government-workflow-detail", pk=pk)

        if action in ("rejected", "returned") and not remarks:
            messages.error(
                request,
                "Please provide official remarks for rejection or return.",
            )
            return redirect("government-workflow-detail", pk=pk)

        with transaction.atomic():
            workflow = (
                models.GovernmentWorkflowCase.objects
                .select_for_update()
                .select_related("land", "administrative_area")
                .get(pk=pk)
            )

            if (
                workflow.status != "in_review"
                or not workflow_user_can_review(
                    request.user, workflow.stage, workflow
                )
            ):
                return HttpResponse(
                    "Workflow stage changed, area is unconfirmed, "
                    "or you are not authorized.",
                    status=403,
                )

            from_stage = workflow.stage
            actor_role = workflow_actor_role(request.user)

            if action == "note":
                if not remarks:
                    messages.error(request, "Please enter a note.")
                    return redirect("government-workflow-detail", pk=pk)

                workflow.official_remarks = remarks
                workflow.assigned_to = request.user
                workflow.save(update_fields=[
                    "official_remarks", "assigned_to", "updated_at",
                ])

            elif action == "approved":
                next_stage = WORKFLOW_NEXT_STAGE[from_stage]
                workflow.stage = next_stage
                workflow.assigned_to = None
                workflow.reviewed_at = timezone.now()
                workflow.status = (
                    "approved" if next_stage == "approved" else "in_review"
                )

                if remarks:
                    workflow.official_remarks = remarks

                workflow.save(update_fields=[
                    "stage", "status", "assigned_to", "reviewed_at",
                    "official_remarks", "updated_at",
                ])

            elif action == "rejected":
                workflow.stage = "rejected"
                workflow.status = "rejected"
                workflow.official_remarks = remarks
                workflow.assigned_to = request.user
                workflow.reviewed_at = timezone.now()
                workflow.save(update_fields=[
                    "stage", "status", "official_remarks", "assigned_to",
                    "reviewed_at", "updated_at",
                ])

            else:
                workflow.stage = "returned_to_citizen"
                workflow.status = "returned"
                workflow.official_remarks = remarks
                workflow.assigned_to = request.user
                workflow.reviewed_at = timezone.now()
                workflow.save(update_fields=[
                    "stage", "status", "official_remarks", "assigned_to",
                    "reviewed_at", "updated_at",
                ])

            models.GovernmentWorkflowEvent.objects.create(
                workflow=workflow,
                actor=request.user,
                actor_role=actor_role,
                action=action,
                from_stage=from_stage,
                to_stage=workflow.stage,
                remarks=remarks,
            )

        messages.success(request, "Workflow action recorded.")
        return redirect("government-workflow-detail", pk=pk)

    return render(
        request,
        "dash/workflow-detail.html",
        {
            "workflow": workflow,
            "can_review": can_review,
            "can_confirm_area": can_confirm_area,
            "is_read_only_reviewer": request.user.groups.filter(
                name__in=["Inspector", "Auditor"]
            ).exists(),
        },
    )

# =========================================================
# FARD REQUEST
# =========================================================

@login_required
def request_fard(request):
    if request.method != "POST":
        return redirect(reverse("my-land"))

    land_id = request.POST.get("land_id")

    if not land_id:
        messages.error(request, "Land ID is required.")
        return redirect(reverse("my-land"))

    try:
        land = models.Land.objects.get(
            id=land_id,
            user=request.user,
            verfy=True
        )
    except models.Land.DoesNotExist:
        messages.error(
            request,
            "Verified land record not found."
        )
        return redirect(reverse("my-land"))

    existing_request = models.FardRequest.objects.filter(
        applicant=request.user,
        land=land,
        status__in=[
            "pending",
            "under_review",
            "approved"
        ]
    ).first()

    if existing_request:
        messages.warning(
            request,
            "A Fard request for this land is already in process."
        )
        return redirect(reverse("my-land"))

    request_no = (
        f"FARD-"
        f"{request.user.id}-"
        f"{land.id}-"
        f"{random.randint(100000, 999999)}"
    )

    purpose = request.POST.get(
        "purpose",
        "Ownership Record"
    ).strip()

    models.FardRequest.objects.create(
        applicant=request.user,
        land=land,
        request_no=request_no,
        purpose=purpose
    )

    messages.success(
        request,
        f"Fard request submitted successfully. Reference: {request_no}"
    )

    return redirect(reverse("my-land"))


# =========================================================
# LAND GALLERY
# =========================================================

class UserLandGallery(LoginRequiredMixin, ListView):
    template_name = 'user/land-gellery.html'
    model = models.Land

    def get_queryset(self):

        return self.model.objects.filter(
            verfy=True,
            for_sell=True
        ).exclude(
            user=self.request.user
        )

    def post(self, request):
        land = request.POST.get('land_id')
        amount = request.POST.get('amount')

        try:
            get_land = self.model.objects.get(
                id=land,
                verfy=True,
                for_sell=True
            )
        except self.model.DoesNotExist:
            return redirect(
                reverse('land-gellery')
            )

        # A user cannot purchase/request their own land.
        if get_land.user_id == request.user.id:
            return redirect(
                reverse('land-gellery')
            )

        # Amount must be a positive integer.
        try:
            amount_value = int(amount)
        except (TypeError, ValueError):
            return redirect(
                reverse('land-gellery')
            )

        if amount_value <= 0:
            return redirect(
                reverse('land-gellery')
            )

        # =================================================
        # BLOCKCHAIN PAYMENT
        # =================================================

        # provider = Web3.HTTPProvider(
        #     'HTTP://127.0.0.1:7545'
        # )

        # w3 = Web3(provider)

        # buyer_dealer_txn = {
        #     'from': self.request.user.wallet,
        #     'to': get_land.user.wallet,
        #     'value': w3.toWei(5, 'ether'),
        #     'gas': 90000,
        #     'gasPrice': 18000000000,
        #     'nonce': 0,
        #     'chainId': 2022
        # }

        # buyer_priv_key = self.request.user.private

        # signed_txn = w3.eth.account.signTransaction(
        #     buyer_dealer_txn,
        #     buyer_priv_key
        # )

        # txn = w3.eth.sendRawTransaction(
        #     signed_txn.rawTransaction
        # )

        # =================================================
        # CHECK EXISTING REQUEST
        # =================================================

        try:
            with transaction.atomic():
                existing_request = models.Request.objects.filter(
                    land_id=land,
                    status=False
                ).first()

                if existing_request:
                    return redirect(
                        reverse('land-gellery')
                    )

                # =================================================
                # CREATE REQUEST
                # =================================================

                new_request = models.Request.objects.create(
                    sender=self.request.user,
                    land=get_land,
                    amount=amount_value
                )

                from app.tax import assess_request
                assess_request(new_request)

        except IntegrityError:
            # Database-level unique constraint protects against
            # simultaneous duplicate pending requests.
            return redirect(
                reverse('land-gellery')
            )

        return redirect(
            reverse('land-gellery')
        )


# =========================================================
# RECEIVED REQUESTS
# =========================================================

class UserReceivedRequest(LoginRequiredMixin, ListView):
    template_name = 'user/my-received-request.html'
    model = models.Request

    def get_queryset(self):

        return self.model.objects.filter(
            land__user=self.request.user,
            status=False
        )

    def post(self, request, *args, **kwargs):

        request_id = request.POST.get('request_id')
        action = request.POST.get('action')

        if not request_id:
            return redirect(
                reverse('received-request')
            )

        if action not in ('accept', 'reject'):
            return redirect(
                reverse('received-request')
            )

        try:
            with transaction.atomic():

                land_request = self.model.objects.select_for_update().get(
                    id=request_id,
                    land__user=request.user,
                    status=False,
                    offer_accept=False,
                    offer_reject=False
                )

                if action == 'accept':

                    land_request.offer_accept = True
                    land_request.offer_reject = False
                    land_request.status = True

                else:

                    land_request.offer_accept = False
                    land_request.offer_reject = True
                    land_request.status = True

                land_request.save(
                    update_fields=[
                        'offer_accept',
                        'offer_reject',
                        'status',
                        'updated_at'
                    ]
                )

        except self.model.DoesNotExist:
            pass

        return redirect(
            reverse('received-request')
        )


# =========================================================
# SENT REQUESTS
# =========================================================


class UserSentRequest(LoginRequiredMixin, ListView):
    template_name = 'user/my-sent-request.html'
    model = models.Request

    def get_queryset(self):
        return self.model.objects.filter(
            sender=self.request.user
        )

    def post(self, request):

        request_id = request.POST.get('land_id')

        if not request_id:
            return redirect(
                reverse('sent-request')
            )

        try:
            get_request = self.model.objects.get(
                id=request_id,
                sender=request.user
            )

            # Payment is allowed only after owner accepts
            if not get_request.offer_accept:
                return redirect(
                    reverse('sent-request')
                )

            # Do not process payment twice
            if get_request.payment:
                return redirect(
                    reverse('sent-request')
                )

            # Payment MUST be verified through the blockchain
            # transaction verification endpoint.
            #
            # This endpoint must never directly set:
            #     payment = True
            #
            # The actual payment verification is handled by:
            #     verify_payment_transaction()

            return redirect(
                reverse('sent-request')
            )

        except self.model.DoesNotExist:

            pass

        return redirect(
            reverse('sent-request')
        )
# =========================================================
# BLOCKCHAIN TEST
# =========================================================

@login_required
def ind(request):

    if not user_has_government_role(
        request.user,
        "Government Officer",
        "Fard Officer",
        "Land Registrar",
        "Auditor",
    ):
        return HttpResponse("403 Forbidden", status=403)

    try:

        a = property_detail(
            "0xDc70A378e41643347C6a099C123D78566E846b54",
            "0x86bcc98F11174e08432A75609c1Da0281138b89a",
            1
        )

        return HttpResponse(a)

    except Exception as e:

        return HttpResponse(
            f"Blockchain error: {e}"
        )
@login_required
def verify_payment_transaction(request):

    if request.method != "POST":
        return JsonResponse(
            {"success": False, "error": "POST request required."},
            status=405
        )

    request_id = request.POST.get("request_id")
    tx_hash = request.POST.get("tx_hash")

    if not request_id:
        return JsonResponse(
            {
                "success": False,
                "error": "Request ID is required."
            },
            status=400
        )

    try:

        land_request = models.Request.objects.get(
            id=request_id,
            sender=request.user
        )

        # Payment is allowed only after owner accepts
        if not land_request.offer_accept:
            return JsonResponse(
                {
                    "success": False,
                    "error": "Owner has not accepted this offer."
                },
                status=400
            )

        # Do not process payment twice
        if land_request.payment:
            return JsonResponse(
                {
                    "success": False,
                    "error": "Payment already completed."
                },
                status=400
            )

        # Re-check both participants on BOTH payment requests.
        from app.nadra_mock import identity_missing
        missing_role = identity_missing(land_request)
        if missing_role:
            return JsonResponse(
                {
                    "success": False,
                    "error": (
                        "Identity verification requirements are not satisfied "
                        "for the " + missing_role +
                        ". Official provider verification, paid fee and "
                        "unexpired verification are required."
                    ),
                },
                status=403,
            )

        # Get wallets from database
        seller_wallet = land_request.land.user.wallet
        buyer_wallet = request.user.wallet

        # -------------------------------------------------
        # FIRST REQUEST:
        # Return payment information to the browser.
        # No payment is marked as complete here.
        # -------------------------------------------------
        if not tx_hash:
            web3 = Web3(
                Web3.HTTPProvider(settings.GANACHE_URL)
            )

            if not web3.is_connected():
                return JsonResponse(
                    {
                        "success": False,
                        "error": "Cannot connect to Ganache."
                    },
                    status=500
                )

            # TEST DEVELOPMENT CONVERSION:
            # 1 PKR = 0.000001 ETH
            amount_eth = float(land_request.amount) * 0.000001

            amount_wei = web3.to_wei(
                amount_eth,
                "ether"
            )

            return JsonResponse(
                {
                    "success": True,
                    "seller_wallet": seller_wallet,
                    "amount_wei": str(amount_wei),
                    **__import__("app.escrow", fromlist=["x"]).pay_extra(land_request, seller_wallet)
                }
            )

        # -------------------------------------------------
        # SECOND REQUEST:
        # Verify the MetaMask transaction.
        # -------------------------------------------------

        web3 = Web3(
            Web3.HTTPProvider(settings.GANACHE_URL)
        )

        if not web3.is_connected():
            return JsonResponse(
                {
                    "success": False,
                    "error": "Cannot connect to Ganache."
                },
                status=500
            )

        tx = web3.eth.get_transaction(tx_hash)

        # Verify buyer
        if tx["from"].lower() != buyer_wallet.lower():
            return JsonResponse(
                {
                    "success": False,
                    "error": "Transaction sender does not match buyer wallet."
                },
                status=400
            )

        # Verify seller
        if tx["to"].lower() != (land_request.land.contract_id if __import__("app.escrow", fromlist=["x"]).enabled() else seller_wallet).lower():
            return JsonResponse(
                {
                    "success": False,
                    "error": "Transaction recipient does not match seller wallet."
                },
                status=400
            )

        # Verify exact payment amount
        expected_amount_eth = float(land_request.amount) * 0.000001
        expected_amount_wei = web3.to_wei(
            expected_amount_eth,
            "ether"
        )

        if tx["value"] != expected_amount_wei:
            return JsonResponse(
                {
                    "success": False,
                    "error": "Transaction amount does not match the request amount."
                },
                status=400
            )

        _pe = __import__("app.escrow", fromlist=["x"]).payment_error(tx, land_request, seller_wallet)
        if _pe:
            return JsonResponse({"success": False, "error": _pe}, status=400)

        # Get receipt
        receipt = web3.eth.get_transaction_receipt(tx_hash)

        # Transaction must succeed
        if receipt["status"] != 1:
            return JsonResponse(
                {
                    "success": False,
                    "error": "Blockchain transaction failed."
                },
                status=400
            )

        # Save only after blockchain verification.
        #
        # Use a conditional database update so that two concurrent
        # submissions cannot both mark the same request as paid.
        # The unique_payment_tx_hash constraint separately prevents
        # the same blockchain transaction from being reused.
        try:
            with transaction.atomic():
                updated = models.Request.objects.filter(
                    id=land_request.id,
                    sender=request.user,
                    payment=False,
                ).update(
                    payment=True,
                    tx_hash=tx_hash,
                    updated_at=timezone.now(),
                )

                if updated != 1:
                    return JsonResponse(
                        {
                            "success": False,
                            "error": "Payment has already been processed."
                        },
                        status=409
                    )

        except IntegrityError:
            return JsonResponse(
                {
                    "success": False,
                    "error": "This blockchain transaction has already been used."
                },
                status=409
            )

        logger.info(
            "Blockchain payment verified successfully "
            "request_id=%s",
            land_request.id,
        )

        return JsonResponse(
            {
                "success": True,
                "tx_hash": tx_hash
            }
        )

    except models.Request.DoesNotExist:

        return JsonResponse(
            {
                "success": False,
                "error": "Request not found."
            },
            status=404
        )

    except Exception:

        logger.exception(
            "Unexpected error while verifying blockchain payment"
        )

        return JsonResponse(
            {
                "success": False,
                "error": "An internal error occurred while verifying the payment."
            },
            status=500
        )



# =========================================================
# SELLER PENDING LAND TRANSFERS
# =========================================================

class SellerLandTransfer(LoginRequiredMixin, ListView):
    template_name = 'user/seller-land-transfer.html'
    model = models.Request

    def get_queryset(self):

        return self.model.objects.filter(
            land__user=self.request.user,
            payment=True,
            offer_accept=True,
            inspector_approval=False
        )


# =========================================================
# GOVERNMENT OFFICIAL LAND RECORDS
# =========================================================

class GovernmentLandRecordList(LoginRequiredMixin, UserPassesTestMixin, ListView):
    model = models.OfficialLandRecord
    template_name = "dash/official-land-records.html"
    context_object_name = "records"

    def test_func(self):
        return user_has_government_role(
            self.request.user,
            "Patwari",
            "Kanungo",
            "Tehsildar",
            "Government Officer",
            "Land Registrar",
            "Fard Officer",
            "Auditor",
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        context["is_government_officer"] = user_has_government_role(
            self.request.user,
            "Government Officer",
        )
        context["is_land_registrar"] = user_has_government_role(
            self.request.user,
            "Land Registrar",
        )

        return context

    def get_queryset(self):
        queryset = (
            models.OfficialLandRecord.objects
            .select_related(
                "land",
                "land__user",
                "administrative_area",
            )
            .order_by("-pk")
        )
        return scope_queryset_by_area(
            queryset,
            self.request.user,
            "administrative_area_id",
            roles=(
                "Patwari",
                "Kanungo",
                "Tehsildar",
                "Government Officer",
                "Land Registrar",
                "Fard Officer",
                "Auditor",
            ),
        )


class GovernmentOfficialLandRecordCreate(
    LoginRequiredMixin,
    UserPassesTestMixin,
    CreateView
):
    model = models.OfficialLandRecord
    form_class = OfficialLandRecordForm
    template_name = "dash/official-land-record-form.html"
    success_url = reverse_lazy("government-land-records")

    MANAGE_ROLES = (
        "Government Officer",
        "Land Registrar",
    )

    def test_func(self):
        return user_has_government_role(
            self.request.user,
            *self.MANAGE_ROLES,
        )

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def form_valid(self, form):
        land_id = form.cleaned_data["land"].pk
        reason = form.cleaned_data["reason"]
        source_reference = form.cleaned_data["source_reference"]
        evidence = form.cleaned_data.get("evidence_document")

        evidence_sha256 = ""

        if evidence:
            digest = hashlib.sha256()
            for chunk in evidence.chunks():
                digest.update(chunk)
            evidence_sha256 = digest.hexdigest()

        try:
            with transaction.atomic():
                # Lock the citizen land application first.
                land = (
                    models.Land.objects
                    .select_for_update()
                    .get(pk=land_id)
                )

                # Lock and re-read the workflow; never trust submitted area.
                workflow = (
                    models.GovernmentWorkflowCase.objects
                    .select_for_update()
                    .get(land_id=land.pk)
                )

                if (
                    workflow.stage != "approved"
                    or workflow.status != "approved"
                ):
                    form.add_error(
                        "land",
                        "The government application must receive final "
                        "Land Registrar approval before an official record "
                        "can be registered.",
                    )
                    return self.form_invalid(form)

                if (
                    not workflow.administrative_area_confirmed
                    or workflow.administrative_area_id is None
                ):
                    form.add_error(
                        "land",
                        "The government jurisdiction has not been confirmed.",
                    )
                    return self.form_invalid(form)

                area = (
                    models.AdministrativeArea.objects
                    .select_for_update()
                    .get(pk=workflow.administrative_area_id)
                )

                if not area.is_active:
                    form.add_error(
                        "land",
                        "The confirmed administrative area is inactive.",
                    )
                    return self.form_invalid(form)

                if not has_area_access(
                    self.request.user,
                    area.pk,
                    roles=self.MANAGE_ROLES,
                ):
                    form.add_error(
                        "land",
                        "You are not authorized to register records in this jurisdiction.",
                    )
                    return self.form_invalid(form)

                # Recheck the one-to-one relationship while holding the
                # land row lock.
                if models.OfficialLandRecord.objects.filter(
                    land_id=land.pk
                ).exists():
                    form.add_error(
                        "land",
                        "An official land record already exists for this land.",
                    )
                    return self.form_invalid(form)

                # These fields are assigned only by the server.
                form.instance.land = land
                form.instance.administrative_area = area
                form.instance.status = "active"
                form.instance.government_verified = False
                form.instance.verification_date = None

                self.object = form.save()

                models.OfficialLandRecordAuditLog.objects.create(
                    record=self.object,
                    action="created",
                    performed_by=self.request.user,
                    reason=reason,
                    source_reference=source_reference,
                    evidence_sha256=evidence_sha256,
                    previous_status="",
                    new_status="active",
                )

        except models.GovernmentWorkflowCase.DoesNotExist:
            form.add_error(
                "land",
                "The selected land has no government workflow.",
            )
            return self.form_invalid(form)

        except IntegrityError:
            form.add_error(
                None,
                "The record could not be registered because a duplicate "
                "land or official record number was detected.",
            )
            return self.form_invalid(form)

        messages.success(
            self.request,
            "Official land record registered successfully. "
            "Government verification is still pending.",
        )
        return redirect(self.get_success_url())


class GovernmentLandRecordDetail(
    LoginRequiredMixin,
    UserPassesTestMixin,
    DetailView
):
    model = models.OfficialLandRecord
    template_name = "dash/official-land-record-detail.html"
    context_object_name = "record"

    def test_func(self):
        return user_has_government_role(
            self.request.user,
            "Patwari",
            "Kanungo",
            "Tehsildar",
            "Government Officer",
            "Land Registrar",
            "Fard Officer",
            "Auditor",
        )

    def get_queryset(self):
        queryset = (
            models.OfficialLandRecord.objects
            .select_related(
                "land",
                "land__user",
                "administrative_area",
            )
        )
        return scope_queryset_by_area(
            queryset,
            self.request.user,
            "administrative_area_id",
            roles=(
                "Patwari",
                "Kanungo",
                "Tehsildar",
                "Government Officer",
                "Land Registrar",
                "Fard Officer",
                "Auditor",
            ),
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        record = self.object

        can_manage = (
            self.request.user.is_superuser
            or user_has_government_role(
                self.request.user,
                "Government Officer",
                "Land Registrar",
            )
        )

        if can_manage and not self.request.user.is_superuser:
            can_manage = has_area_access(
                self.request.user,
                record.administrative_area_id,
                roles=("Government Officer", "Land Registrar"),
            )

        context["can_manage_record"] = can_manage
        context["audit_logs"] = (
            record.audit_logs.select_related("performed_by").all()
        )
        return context


# =========================================================
# =========================================================
# GOVERNMENT LAND PARCEL MANAGEMENT
# =========================================================

class GovernmentLandParcelList(LoginRequiredMixin, UserPassesTestMixin, ListView):
    model = models.GovernmentLandParcel
    template_name = "dash/government-land-parcels.html"
    context_object_name = "parcels"

    def test_func(self):
        return user_has_government_role(
            self.request.user,
            "Patwari",
            "Kanungo",
            "Tehsildar",
            "Government Officer",
            "Land Registrar",
            "Fard Officer",
            "Auditor",
        )

    def get_queryset(self):
        queryset = (
            models.GovernmentLandParcel.objects
            .select_related(
                "administrative_area",
                "application_land",
                "application_land__user",
            )
            .prefetch_related("ownership_records")
            .order_by("-pk")
        )
        return scope_queryset_by_area(
            queryset,
            self.request.user,
            "administrative_area_id",
            roles=(
                "Patwari",
                "Kanungo",
                "Tehsildar",
                "Government Officer",
                "Land Registrar",
                "Fard Officer",
                "Auditor",
            ),
        )


# =========================================================
class GovernmentLandParcelDetail(
    LoginRequiredMixin,
    UserPassesTestMixin,
    DetailView
):
    model = models.GovernmentLandParcel
    template_name = "dash/government-land-parcel-detail.html"
    context_object_name = "parcel"

    def test_func(self):
        return user_has_government_role(
            self.request.user,
            "Patwari",
            "Kanungo",
            "Tehsildar",
            "Government Officer",
            "Land Registrar",
            "Fard Officer",
            "Auditor",
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        parcel = context["parcel"]
        allowed_roles = ("Government Officer", "Land Registrar")
        context["can_manage_parcel"] = (
            user_has_government_role(self.request.user, *allowed_roles)
            and has_area_access(
                self.request.user,
                parcel.administrative_area_id,
                roles=allowed_roles,
            )
        )
        return context

    def get_queryset(self):
        queryset = (
            models.GovernmentLandParcel.objects
            .select_related(
                "administrative_area",
                "application_land",
                "application_land__user",
            )
            .prefetch_related(
                "ownership_records",
                "ownership_records__user",
                "audit_logs",
                "audit_logs__performed_by",
            )
        )
        return scope_queryset_by_area(
            queryset,
            self.request.user,
            "administrative_area_id",
            roles=(
                "Patwari",
                "Kanungo",
                "Tehsildar",
                "Government Officer",
                "Land Registrar",
                "Fard Officer",
                "Auditor",
            ),
        )


# =========================================================


# =========================================================
# GOVERNMENT LAND PARCEL STATUS ACTIONS
# =========================================================

@login_required
def government_official_land_record_action(request, pk):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])

    allowed_roles = ("Government Officer", "Land Registrar")
    if not request.user.is_superuser and not user_has_government_role(
        request.user, *allowed_roles
    ):
        return HttpResponse("Forbidden", status=403)

    action = (request.POST.get("action") or "").strip().lower()
    reason = (request.POST.get("reason") or "").strip()

    valid_actions = {"verify", "block", "dispute", "activate"}
    if action not in valid_actions:
        messages.error(request, "Invalid official land record action.")
        return redirect("government-land-record-detail", pk=pk)

    if len(reason) < 10 or len(reason) > 1000:
        messages.error(
            request,
            "Please provide a reason between 10 and 1000 characters.",
        )
        return redirect("government-land-record-detail", pk=pk)

    with transaction.atomic():
        record = get_object_or_404(
            models.OfficialLandRecord.objects.select_for_update(),
            pk=pk,
        )

        if not has_area_access(
            request.user,
            record.administrative_area_id,
            roles=allowed_roles,
        ):
            return HttpResponse("Forbidden", status=403)

        if not record.administrative_area_id or not models.AdministrativeArea.objects.filter(
            pk=record.administrative_area_id,
            is_active=True,
        ).exists():
            messages.error(
                request,
                "This action is not allowed because the administrative area is inactive or unavailable.",
            )
            return redirect("government-land-record-detail", pk=pk)

        if action == "verify":
            if record.status != "active":
                messages.error(
                    request,
                    "Only an active official land record can be verified.",
                )
                return redirect("government-land-record-detail", pk=pk)

            if record.government_verified:
                messages.warning(
                    request,
                    "This official land record is already verified.",
                )
                return redirect("government-land-record-detail", pk=pk)

            workflow = (
                models.GovernmentWorkflowCase.objects
                .select_for_update()
                .filter(land_id=record.land_id)
                .first()
            )

            if (
                workflow is None
                or workflow.stage != "approved"
                or workflow.status != "approved"
            ):
                messages.error(
                    request,
                    "An official land record can only be verified after "
                    "final Land Registrar approval.",
                )
                return redirect("government-land-record-detail", pk=pk)

            record.government_verified = True
            record.verification_date = timezone.now()
            record.save(
                update_fields=["government_verified", "verification_date"]
            )

            models.OfficialLandRecordAuditLog.objects.create(
                record=record,
                action="verified",
                performed_by=request.user,
                reason=reason,
                previous_status=record.status,
                new_status=record.status,
                source_reference=record.source_reference,
            )

            success_message = (
                "Official land record verified successfully. "
                "The action has been recorded in the audit history."
            )

        else:
            allowed_transitions = {
                "block": {
                    "active": "blocked",
                },
                "dispute": {
                    "active": "disputed",
                    "blocked": "disputed",
                },
                "activate": {
                    "blocked": "active",
                    "disputed": "active",
                },
            }

            new_status = allowed_transitions[action].get(record.status)

            if not new_status:
                messages.error(
                    request,
                    "This status transition is not permitted. Transferred records cannot be changed manually.",
                )
                return redirect("government-land-record-detail", pk=pk)

            previous_status = record.status
            record.status = new_status
            record.save(update_fields=["status", "updated_at"])

            models.OfficialLandRecordAuditLog.objects.create(
                record=record,
                action="status_changed",
                performed_by=request.user,
                reason=reason,
                previous_status=previous_status,
                new_status=new_status,
                source_reference=record.source_reference,
            )

            success_message = (
                "Official land record status changed from {} to {}. "
                "The action has been recorded in the audit history."
            ).format(previous_status, new_status)

    messages.success(request, success_message)
    return redirect("government-land-record-detail", pk=pk)


@login_required
def government_land_parcel_action(request, pk):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])

    allowed_roles = ("Government Officer", "Land Registrar")
    if not user_has_government_role(request.user, *allowed_roles):
        return HttpResponse("Forbidden", status=403)

    action = (request.POST.get("action") or "").strip().lower()
    reason = (request.POST.get("reason") or "").strip()

    valid_actions = {"verify", "block", "unblock", "dispute"}
    if action not in valid_actions:
        messages.error(request, "Invalid parcel action.")
        return redirect("government-land-parcel-detail", pk=pk)

    if not reason:
        messages.error(request, "A reason is required for every parcel action.")
        return redirect("government-land-parcel-detail", pk=pk)

    if len(reason) > 1000:
        messages.error(request, "Reason must be 1000 characters or fewer.")
        return redirect("government-land-parcel-detail", pk=pk)

    try:
        with transaction.atomic():
            parcel = get_object_or_404(
                models.GovernmentLandParcel.objects.select_for_update(),
                pk=pk,
            )

            if not has_area_access(
                request.user,
                parcel.administrative_area_id,
                roles=allowed_roles,
            ):
                return HttpResponse("Forbidden", status=403)

            audit_action = None

            if action == "verify":
                if parcel.government_verified:
                    messages.warning(request, "This parcel is already verified.")
                    return redirect("government-land-parcel-detail", pk=pk)

                if not parcel.application_land_id:
                    messages.error(
                        request,
                        "Verification denied: link an official land record first.",
                    )
                    return redirect("government-land-parcel-detail", pk=pk)

                official_record = models.OfficialLandRecord.objects.filter(
                    land_id=parcel.application_land_id,
                    administrative_area_id=parcel.administrative_area_id,
                    status="active",
                    government_verified=True,
                ).first()

                if official_record is None:
                    messages.error(
                        request,
                        "Verification denied: an active, government-verified "
                        "official record in the same administrative area is required.",
                    )
                    return redirect("government-land-parcel-detail", pk=pk)

                parcel_fields = (
                    ("Khasra number", parcel.khasra_no, official_record.khasra_no),
                    ("Khata number", parcel.khata_no, official_record.khata_no),
                    ("Khatoni number", parcel.khatoni_no, official_record.khatoni_no),
                    ("Land type", parcel.land_type, official_record.land_type),
                )

                mismatches = [
                    label
                    for label, parcel_value, record_value in parcel_fields
                    if not str(parcel_value).strip()
                    or str(parcel_value).strip().casefold()
                    != str(record_value).strip().casefold()
                ]

                if mismatches:
                    messages.error(
                        request,
                        "Verification denied: these parcel fields do not match "
                        "the official record: " + ", ".join(mismatches) + ".",
                    )
                    return redirect("government-land-parcel-detail", pk=pk)

                parcel.government_verified = True
                parcel.verification_date = timezone.now()
                audit_action = "verified"

            elif action == "block":
                if parcel.status in ("transferred", "inactive"):
                    messages.error(
                        request,
                        "Transferred or inactive parcels cannot be blocked.",
                    )
                    return redirect("government-land-parcel-detail", pk=pk)

                if parcel.status == "blocked":
                    messages.warning(request, "This parcel is already blocked.")
                    return redirect("government-land-parcel-detail", pk=pk)

                parcel.status = "blocked"
                audit_action = "blocked"

            elif action == "unblock":
                if parcel.status != "blocked":
                    messages.error(
                        request,
                        "Only a blocked parcel can be unblocked.",
                    )
                    return redirect("government-land-parcel-detail", pk=pk)

                parcel.status = "active"
                audit_action = "unblocked"

            elif action == "dispute":
                if parcel.status in ("transferred", "inactive"):
                    messages.error(
                        request,
                        "Transferred or inactive parcels cannot be marked disputed.",
                    )
                    return redirect("government-land-parcel-detail", pk=pk)

                if parcel.status == "disputed":
                    messages.warning(request, "This parcel is already disputed.")
                    return redirect("government-land-parcel-detail", pk=pk)

                parcel.status = "disputed"
                audit_action = "disputed"

            parcel.save()

            models.GovernmentParcelAuditLog.objects.create(
                parcel=parcel,
                action=audit_action,
                performed_by=request.user,
                reason=reason,
            )

    except models.GovernmentLandParcel.DoesNotExist:
        return HttpResponse("Not found", status=404)

    messages.success(
        request,
        "Parcel action recorded successfully: " + audit_action + ".",
    )
    return redirect("government-land-parcel-detail", pk=pk)


# =========================================================
# GOVERNMENT LAND PARCEL CREATE
# =========================================================

class GovernmentLandParcelCreate(
    LoginRequiredMixin,
    UserPassesTestMixin,
    CreateView
):
    model = models.GovernmentLandParcel
    form_class = GovernmentLandParcelForm
    template_name = "dash/government-land-parcel-form.html"
    success_url = reverse_lazy("government-land-parcels")

    def test_func(self):
        return user_has_government_role(
            self.request.user,
            "Government Officer",
            "Land Registrar",
        )

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def form_valid(self, form):
        allowed_roles = (
            "Government Officer",
            "Land Registrar",
        )

        area = form.cleaned_data.get("administrative_area")
        application_land = form.cleaned_data.get("application_land")

        # Check authorization again on the server before saving anything.
        if area is None or not has_area_access(
            self.request.user,
            area.pk if area else None,
            roles=allowed_roles,
        ):
            form.add_error(
                "administrative_area",
                "You are not authorized to create a parcel in this area.",
            )
            return self.form_invalid(form)

        if application_land is not None and not has_land_area_access(
            self.request.user,
            application_land.pk,
            roles=allowed_roles,
        ):
            form.add_error(
                "application_land",
                "You are not authorized to link land outside your assigned jurisdiction.",
            )
            return self.form_invalid(form)

        with transaction.atomic():
            response = super().form_valid(form)

            models.GovernmentParcelAuditLog.objects.create(
                parcel=self.object,
                action="created",
                performed_by=self.request.user,
                reason="Government land parcel created.",
            )

            return response


# =========================================================
# GOVERNMENT FARD MANAGEMENT


# =========================================================

class GovernmentFardRequests(LoginRequiredMixin, UserPassesTestMixin, ListView):
    model = models.FardRequest
    template_name = "dash/fard-requests.html"
    context_object_name = "fard_requests"

    def test_func(self):
        return user_has_government_role(
            self.request.user,
            "Government Officer",
            "Fard Officer",
            "Land Registrar",
            "Auditor",
        )

    def get_queryset(self):
        queryset = (
            models.FardRequest.objects
            .select_related(
                "applicant",
                "land",
            )
            .order_by("-created_at")
        )
        return scope_land_related_queryset(
            queryset,
            self.request.user,
            "land",
            roles=(
                "Government Officer",
                "Fard Officer",
                "Land Registrar",
                "Auditor",
            ),
        )


# =========================================================
# GOVERNMENT FARD REVIEW
# =========================================================

@login_required
def government_fard_review(request):
    if not user_has_government_role(
        request.user,
        "Government Officer",
    ):
        return HttpResponse("403 Forbidden", status=403)

    if request.method != "POST":
        return redirect(reverse("government-fard-requests"))

    request_id = request.POST.get("request_id")

    if not request_id:
        messages.error(request, "Fard request ID is required.")
        return redirect(reverse("government-fard-requests"))

    try:
        fard_request = (
            models.FardRequest.objects
            .select_related("land")
            .get(id=request_id)
        )
    except models.FardRequest.DoesNotExist:
        messages.error(request, "Fard request not found.")
        return redirect(reverse("government-fard-requests"))

    if not has_land_area_access(
        request.user,
        fard_request.land_id,
        roles=("Government Officer",),
    ):
        return HttpResponse("403 Forbidden", status=403)

    if fard_request.status != "pending":
        messages.warning(
            request,
            "Only pending Fard requests can be moved to review."
        )
        return redirect(reverse("government-fard-requests"))

    fard_request.status = "under_review"
    fard_request.government_remarks = (
        request.POST.get(
            "government_remarks",
            ""
        ).strip()
    )
    fard_request.reviewed_at = timezone.now()

    fard_request.save(
        update_fields=[
            "status",
            "government_remarks",
            "reviewed_at",
            "updated_at",
        ]
    )

    messages.success(
        request,
        f"Fard request {fard_request.request_no} is now under review."
    )

    return redirect(reverse("government-fard-requests"))


# =========================================================
# GOVERNMENT FARD DECISION
# =========================================================

@login_required
def government_fard_decision(request):
    if not user_has_government_role(
        request.user,
        "Government Officer",
    ):
        return HttpResponse("403 Forbidden", status=403)

    if request.method != "POST":
        return redirect(reverse("government-fard-requests"))

    request_id = request.POST.get("request_id")
    decision = request.POST.get("decision")

    if not request_id:
        messages.error(request, "Fard request ID is required.")
        return redirect(reverse("government-fard-requests"))

    if decision not in ["approved", "rejected"]:
        messages.error(request, "Invalid Fard decision.")
        return redirect(reverse("government-fard-requests"))

    try:
        fard_request = (
            models.FardRequest.objects
            .select_related("land")
            .get(id=request_id)
        )
    except models.FardRequest.DoesNotExist:
        messages.error(request, "Fard request not found.")
        return redirect(reverse("government-fard-requests"))

    if not has_land_area_access(
        request.user,
        fard_request.land_id,
        roles=("Government Officer",),
    ):
        return HttpResponse("403 Forbidden", status=403)

    if fard_request.status != "under_review":
        messages.warning(
            request,
            "Only Fard requests under review can be approved or rejected."
        )
        return redirect(reverse("government-fard-requests"))

    government_remarks = request.POST.get(
        "government_remarks",
        ""
    ).strip()

    fard_request.status = decision
    fard_request.government_remarks = government_remarks
    fard_request.reviewed_at = timezone.now()

    fard_request.save(
        update_fields=[
            "status",
            "government_remarks",
            "reviewed_at",
            "updated_at",
        ]
    )

    if decision == "approved":
        messages.success(
            request,
            f"Fard request {fard_request.request_no} approved successfully."
        )
    else:
        messages.warning(
            request,
            f"Fard request {fard_request.request_no} rejected."
        )

    return redirect(reverse("government-fard-requests"))


# =========================================================
# GOVERNMENT ISSUE FARD
# =========================================================

@login_required
def government_issue_fard(request):
    if not user_has_government_role(
        request.user,
        "Fard Officer",
    ):
        return HttpResponse("403 Forbidden", status=403)

    if request.method != "POST":
        return redirect(reverse("government-fard-requests"))

    request_id = request.POST.get("request_id")

    if not request_id:
        messages.error(request, "Fard request ID is required.")
        return redirect(reverse("government-fard-requests"))

    created_fard = None
    saved_document = None

    try:
        with transaction.atomic():
            # Lock the request so two government users cannot issue
            # the same approved request at the same time.
            fard_request = (
                models.FardRequest.objects
                .select_for_update()
                .select_related(
                    "applicant",
                    "land",
                )
                .get(id=request_id)
            )

            if not has_land_area_access(
                request.user,
                fard_request.land_id,
                roles=("Fard Officer",),
            ):
                return HttpResponse("403 Forbidden", status=403)

            if fard_request.status != "approved":
                messages.warning(
                    request,
                    "Only approved Fard requests can be issued."
                )
                return redirect(reverse("government-fard-requests"))

            existing_fard = models.Fard.objects.filter(
                request=fard_request
            ).first()

            if existing_fard:
                messages.warning(
                    request,
                    f"Fard {existing_fard.fard_no} has already been issued."
                )
                return redirect(reverse("government-fard-requests"))

            # Revalidate ownership and government records immediately
            # before issuing a government Fard.
            land = fard_request.land
            applicant = fard_request.applicant

            if land.user_id != applicant.pk:
                raise ValueError(
                    "Fard issuance denied: the applicant is no longer "
                    "the application land owner."
                )

            official_record = (
                models.OfficialLandRecord.objects
                .select_for_update()
                .filter(land_id=land.pk)
                .first()
            )

            if (
                official_record is None
                or official_record.status != "active"
                or not official_record.government_verified
            ):
                raise ValueError(
                    "Fard issuance denied: an active, government-verified "
                    "official land record is required."
                )

            parcel = (
                models.GovernmentLandParcel.objects
                .select_for_update()
                .filter(application_land_id=land.pk)
                .first()
            )

            if parcel is not None:
                if (
                    parcel.status != "active"
                    or not parcel.government_verified
                ):
                    raise ValueError(
                        "Fard issuance denied: the linked government "
                        "parcel must be active and government-verified."
                    )

                if (
                    parcel.administrative_area_id
                    != official_record.administrative_area_id
                ):
                    raise ValueError(
                        "Fard issuance denied: the parcel jurisdiction "
                        "does not match the official land record."
                    )

                # Keep parcel identifiers consistent with the verified
                # official record at the point of Fard issuance.
                parcel_fields = (
                    ("Khasra number", parcel.khasra_no, official_record.khasra_no),
                    ("Khata number", parcel.khata_no, official_record.khata_no),
                    ("Khatoni number", parcel.khatoni_no, official_record.khatoni_no),
                    ("Land type", parcel.land_type, official_record.land_type),
                )

                for label, parcel_value, record_value in parcel_fields:
                    if (
                        str(parcel_value).strip().casefold()
                        != str(record_value).strip().casefold()
                    ):
                        raise ValueError(
                            "Fard issuance denied: parcel {} does not "
                            "match the official land record.".format(label)
                        )

                today = timezone.localdate()

                ownership_records = list(
                    models.GovernmentParcelOwnership.objects
                    .select_for_update()
                    .filter(
                        parcel_id=parcel.pk,
                        is_current=True,
                        government_verified=True,
                    )
                    .filter(
                        Q(valid_from__isnull=True)
                        | Q(valid_from__lte=today)
                    )
                    .filter(
                        Q(valid_until__isnull=True)
                        | Q(valid_until__gte=today)
                    )
                )

                applicant_cnic = (
                    str(applicant.cnic or "").strip().replace("-", "")
                )

                applicant_is_verified_owner = False

                for ownership in ownership_records:
                    if ownership.user_id == applicant.pk:
                        recorded_cnic = (
                            str(ownership.owner_cnic or "")
                            .strip()
                            .replace("-", "")
                        )

                        if (
                            recorded_cnic
                            and applicant_cnic
                            and recorded_cnic != applicant_cnic
                        ):
                            continue

                        applicant_is_verified_owner = True
                        break

                    # A record linked to a different account must never
                    # be reassigned by a matching CNIC alone.
                    if ownership.user_id is not None:
                        continue

                    recorded_cnic = (
                        str(ownership.owner_cnic or "")
                        .strip()
                        .replace("-", "")
                    )

                    if (
                        applicant_cnic
                        and recorded_cnic
                        and recorded_cnic == applicant_cnic
                    ):
                        applicant_is_verified_owner = True
                        break

                if not applicant_is_verified_owner:
                    raise ValueError(
                        "Fard issuance denied: no current, government-verified "
                        "ownership record matches the applicant."
                    )

            # Generate a unique Fard number.
            fard_no = (
                f"FARD-ISSUED-"
                f"{fard_request.land.id}-"
                f"{random.randint(100000, 999999)}"
            )

            # Create the DB object first so auto_now_add gives us
            # the actual issue date used by the PDF.
            fard = models.Fard.objects.create(
                fard_no=fard_no,
                request=fard_request,
                land=fard_request.land,
                owner=fard_request.applicant,
                is_verified=False,
                remarks=fard_request.government_remarks,
            )

            created_fard = fard

            # Generate the exact PDF that will be stored and hashed.
            pdf_buffer = generate_fard_pdf(fard)
            pdf_bytes = pdf_buffer.getvalue()

            if not pdf_bytes:
                raise ValueError(
                    "Fard PDF generation returned an empty document."
                )

            filename = f"{fard.fard_no}.pdf"

            fard.document.save(
                filename,
                ContentFile(pdf_bytes),
                save=False,
            )

            # Save the document before calculating its hash.
            fard.save(
                update_fields=[
                    "document",
                    "updated_at",
                ]
            )

            saved_document = fard.document.name

            # IMPORTANT:
            # Hash the exact file stored by Django, not the original
            # in-memory PDF buffer.
            document_hash = calculate_document_hash_hex(
                fard.document.path
            )

            # Register the exact stored PDF hash on the blockchain.
            blockchain_result = register_fard(
                fard_no=fard.fard_no,
                land_id=fard.land.id,
                document_hash=document_hash,
            )

            if blockchain_result.get("status") != 1:
                raise RuntimeError(
                    "Blockchain Fard registration failed."
                )

            transaction_hash = blockchain_result.get(
                "transactionHash"
            )

            if not transaction_hash:
                raise RuntimeError(
                    "Blockchain registration succeeded, "
                    "but no transaction hash was returned."
                )

            # Only mark the Fard verified after successful blockchain
            # registration.
            fard.blockchain_tx_hash = transaction_hash
            fard.is_verified = True

            fard.save(
                update_fields=[
                    "blockchain_tx_hash",
                    "is_verified",
                    "updated_at",
                ]
            )

            # Only now mark the government request as issued.
            fard_request.status = "issued"
            fard_request.reviewed_at = timezone.now()

            fard_request.save(
                update_fields=[
                    "status",
                    "reviewed_at",
                    "updated_at",
                ]
            )

            # Record the successful Fard issuance in the government audit log.
            models.FardAuditLog.objects.create(
                fard=fard,
                action="issued",
                performed_by=request.user,
                reason=fard_request.government_remarks,
                blockchain_tx_hash=transaction_hash,
                document_hash=document_hash,
                notes=(
                    "Fard issued successfully after PDF generation, "
                    "document hashing, and blockchain registration."
                ),
            )

        messages.success(
            request,
            f"Fard {fard.fard_no} issued successfully and "
            f"registered on blockchain."
        )

    except models.FardRequest.DoesNotExist:
        messages.error(
            request,
            "Fard request not found."
        )

    except Exception as exc:
        # Django DB transaction will roll back the Fard record.
        # Remove the generated file as well because files are not
        # automatically rolled back with database transactions.
        if created_fard is not None:
            try:
                if created_fard.document:
                    created_fard.document.delete(save=False)
            except Exception:
                pass

        messages.error(
            request,
            f"Fard issuance failed: {exc}"
        )

    return redirect(reverse("government-fard-requests"))


# =========================================================
# PUBLIC FARD VERIFICATION
# =========================================================

def verify_fard(request):
    fard_no = request.GET.get("fard_no", "").strip()

    fard = None
    verification_status = None
    blockchain_result = None
    local_document_hash = None
    verification_error = None

    if fard_no:
        try:
            fard = (
                models.Fard.objects
                .select_related(
                    "land",
                    "owner",
                    "request",
                )
                .get(fard_no=fard_no)
            )

            # Basic Django record check
            if (
                fard.request.status != "issued"
                or not fard.is_verified
            ):
                verification_status = "invalid"

            elif fard.is_revoked:
                # Local revocation must be authoritative even if the
                # blockchain is temporarily unavailable.
                verification_status = "revoked"

            elif (
                fard.valid_until is not None
                and timezone.now() >= fard.valid_until
            ):
                # An expired Fard must never be reported as valid.
                verification_status = "expired"

            else:
                try:
                    # Read-only blockchain verification
                    blockchain_result = verify_fard_on_blockchain(
                        fard.fard_no
                    )

                    if not blockchain_result["exists"]:
                        verification_status = "blockchain_not_found"

                    elif blockchain_result["revoked"]:
                        verification_status = "revoked"

                    elif int(blockchain_result["landId"]) != int(
                        fard.land.id
                    ):
                        verification_status = "land_mismatch"

                    elif not fard.document:
                        verification_status = "document_missing"

                    else:
                        # Calculate the SHA-256 hash of the actual
                        # PDF stored by Django.
                        local_document_hash = (
                            calculate_document_hash_hex(
                                fard.document.path
                            )
                        )

                        blockchain_document_hash = (
                            blockchain_result["documentHash"]
                            .replace("0x", "")
                            .lower()
                        )

                        if (
                            local_document_hash.lower()
                            != blockchain_document_hash
                        ):
                            verification_status = "document_tampered"
                        else:
                            verification_status = "valid"

                            # Record successful verification only when
                            # performed by an authenticated government
                            # superuser.
                            #
                            # The same Fard + blockchain transaction +
                            # document hash must not create duplicate
                            # verification audit records.
                            # Public verification remains read-only.
                            if getattr(
                                request.user,
                                "is_superuser",
                                False
                            ):
                                existing_verification = (
                                    models.FardAuditLog.objects.filter(
                                        fard=fard,
                                        action="verified",
                                        blockchain_tx_hash=(
                                            fard.blockchain_tx_hash
                                        ),
                                        document_hash=(
                                            local_document_hash
                                        ),
                                    )
                                    .order_by("-created_at")
                                    .first()
                                )

                                if existing_verification is None:
                                    models.FardAuditLog.objects.create(
                                        fard=fard,
                                        action="verified",
                                        performed_by=request.user,
                                        blockchain_tx_hash=(
                                            fard.blockchain_tx_hash
                                        ),
                                        document_hash=(
                                            local_document_hash
                                        ),
                                        reason="",
                                        notes=(
                                            "Fard successfully verified "
                                            "against blockchain record and "
                                            "stored document hash."
                                        ),
                                    )

                except Exception as exc:
                    verification_status = "blockchain_error"
                    verification_error = str(exc)

        except models.Fard.DoesNotExist:
            verification_status = "not_found"

    return render(
        request,
        "dash/fard-verification.html",
        {
            "fard": fard,
            "fard_no": fard_no,
            "verification_status": verification_status,
            "blockchain_result": blockchain_result,
            "local_document_hash": local_document_hash,
            "verification_error": verification_error,
        },
    )


# =========================================================
# GOVERNMENT FARD DETAIL
# =========================================================

@login_required
def government_revoke_fard(request):
    """
    Government-only Fard revocation.

    The blockchain transaction is the source of truth for revocation.
    Local database fields store the government audit information.
    """
    if not user_has_government_role(
        request.user,
        "Fard Officer",
    ):
        return HttpResponse("403 Forbidden", status=403)

    if request.method != "POST":
        return redirect(reverse("government-fard-requests"))

    fard_id = request.POST.get("fard_id")
    revocation_reason = request.POST.get("revocation_reason", "").strip()

    if not fard_id:
        messages.error(request, "Fard ID is required.")
        return redirect(reverse("government-fard-requests"))

    if not revocation_reason:
        messages.error(request, "Revocation reason is required.")
        return redirect(reverse("government-fard-detail", kwargs={"pk": fard_id}))

    try:
        fard = (
            models.Fard.objects
            .select_related("request", "land", "owner")
            .get(id=fard_id)
        )
    except models.Fard.DoesNotExist:
        messages.error(request, "Fard not found.")
        return redirect(reverse("government-fard-requests"))

    if not has_land_area_access(
        request.user,
        fard.land_id,
        roles=("Fard Officer",),
    ):
        return HttpResponse("403 Forbidden", status=403)

    # Prevent duplicate local revocation attempts.
    if fard.is_revoked:
        messages.warning(request, "This Fard is already revoked.")
        return redirect(
            reverse("government-fard-detail", kwargs={"pk": fard.pk})
        )

    try:
        transaction_hash = ""

        # First attempt the normal blockchain revocation.
        try:
            blockchain_result = revoke_fard(fard.fard_no)

            if blockchain_result.get("status") == 1:
                transaction_hash = blockchain_result.get(
                    "transactionHash", ""
                )

            if not transaction_hash:
                raise RuntimeError(
                    "Revocation transaction was not fully confirmed."
                )

        except Exception as initial_error:
            # The transaction may have been mined even if receipt handling
            # failed. Check the chain without broadcasting another transaction.
            try:
                recovery_result = recover_fard_revocation(fard.fard_no)
            except Exception as recovery_error:
                raise RuntimeError(
                    "Blockchain revocation could not be confirmed. "
                    "Initial error: {}; recovery error: {}".format(
                        initial_error,
                        recovery_error,
                    )
                ) from recovery_error

            if (
                not recovery_result.get("revoked")
                or not recovery_result.get("transactionHash")
            ):
                raise RuntimeError(
                    "Blockchain revocation is not confirmed. "
                    "Initial error: {}".format(initial_error)
                )

            transaction_hash = recovery_result["transactionHash"]

        # Save the local Fard state and its audit record together.
        current_document_hash = ""
        if fard.document:
            try:
                current_document_hash = calculate_document_hash_hex(
                    fard.document.path
                )
            except Exception:
                current_document_hash = ""

        with transaction.atomic():
            fard.is_revoked = True
            fard.revoked_at = timezone.now()
            fard.revoked_by = request.user
            fard.revocation_reason = revocation_reason
            fard.revocation_tx_hash = transaction_hash
            fard.save(
                update_fields=[
                    "is_revoked",
                    "revoked_at",
                    "revoked_by",
                    "revocation_reason",
                    "revocation_tx_hash",
                    "updated_at",
                ]
            )

            models.FardAuditLog.objects.create(
                fard=fard,
                action="revoked",
                performed_by=request.user,
                blockchain_tx_hash=transaction_hash,
                document_hash=current_document_hash,
                reason=revocation_reason,
                notes=(
                    "Fard revocation confirmed on blockchain. "
                    "Transaction hash: {}".format(transaction_hash)
                ),
            )

        messages.success(
            request,
            f"Fard {fard.fard_no} has been revoked successfully. "
            f"Blockchain TX: {transaction_hash}"
        )

    except Exception as exc:
        messages.error(
            request,
            f"Fard revocation could not be confirmed or saved: {exc}"
        )

    return redirect(
        reverse("government-fard-detail", kwargs={"pk": fard.pk})
    )


class GovernmentFardDetail(LoginRequiredMixin, UserPassesTestMixin, DetailView):
    model = models.Fard

    def test_func(self):
        return user_has_government_role(
            self.request.user,
            "Government Officer",
            "Fard Officer",
            "Land Registrar",
            "Auditor",
        )
    template_name = "dash/fard-detail.html"
    context_object_name = "fard"

    def get_queryset(self):
        queryset = (
            models.Fard.objects
            .select_related(
                "request",
                "land",
                "owner",
                "revoked_by",
            )
            .prefetch_related(
                "audit_logs__performed_by",
            )
        )
        return scope_land_related_queryset(
            queryset,
            self.request.user,
            "land",
            roles=(
                "Government Officer",
                "Fard Officer",
                "Land Registrar",
                "Auditor",
            ),
        )


# =========================================================
# COURT CASES AND VERIFIED COURT ORDERS
# =========================================================

COURT_VIEW_ROLES = (
    "Patwari",
    "Kanungo",
    "Tehsildar",
    "Government Officer",
    "Land Registrar",
    "Auditor",
    "Judge",
)

COURT_VERIFY_ROLES = (
    "Tehsildar",
    "Government Officer",
    "Land Registrar",
)


def _court_case_has_area_access(user, court_case, roles=None):
    """
    Fail closed when a linked land record has no official area.
    If a case links both a Land and a government parcel, the user
    must have access to both linked areas.
    """
    if not getattr(user, "is_authenticated", False):
        return False

    if user.is_superuser:
        return True

    roles = roles or COURT_VIEW_ROLES

    if not user.groups.filter(name__in=roles).exists():
        return False

    linked_area_ids = []

    if court_case.parcel_id:
        parcel_area_id = (
            models.GovernmentLandParcel.objects
            .filter(pk=court_case.parcel_id)
            .values_list("administrative_area_id", flat=True)
            .first()
        )
        if parcel_area_id is None:
            return False
        linked_area_ids.append(parcel_area_id)

    if court_case.land_id:
        land_area_id = (
            models.OfficialLandRecord.objects
            .filter(land_id=court_case.land_id)
            .values_list("administrative_area_id", flat=True)
            .first()
        )
        if land_area_id is None:
            return False
        linked_area_ids.append(land_area_id)

    if not linked_area_ids:
        return False

    return all(
        has_area_access(user, area_id, roles=roles)
        for area_id in linked_area_ids
    )


def _court_cases_visible_to(user):
    """Build a jurisdiction-scoped court-case queryset."""
    from django.db.models import Q
    from app.government_access import area_ids_for_user

    queryset = (
        models.LandCourtCase.objects
        .select_related(
            "land",
            "parcel",
            "parcel__administrative_area",
            "created_by",
        )
        .prefetch_related("orders")
        .order_by("-created_at")
    )

    if not getattr(user, "is_authenticated", False):
        return queryset.none()

    if user.is_superuser:
        return queryset

    allowed_ids = area_ids_for_user(user, roles=COURT_VIEW_ROLES)
    if not allowed_ids:
        return queryset.none()

    # Cases linked to a parcel only, with a matching assigned area.
    parcel_only = Q(
        parcel__isnull=False,
        parcel__administrative_area_id__in=allowed_ids,
        land__isnull=True,
    )

    # Cases linked to a land record only, with a mapped official area.
    land_only = Q(
        land__isnull=False,
        land__official_record__administrative_area_id__in=allowed_ids,
        parcel__isnull=True,
    )

    # If both links exist, BOTH areas must be within the user's scope.
    both_links = (
        Q(
            parcel__isnull=False,
            parcel__administrative_area_id__in=allowed_ids,
        )
        & Q(
            land__isnull=False,
            land__official_record__administrative_area_id__in=allowed_ids,
        )
    )

    return queryset.filter(
        parcel_only | land_only | both_links
    ).distinct()



@login_required
def government_court_case_create(request):
    """Register a court case against an officially mapped land record or parcel."""
    from django.contrib import messages
    from django.db import IntegrityError
    from django.utils.dateparse import parse_date
    from app.government_access import area_ids_for_user

    allowed_roles = COURT_VERIFY_ROLES
    if not request.user.is_superuser and not user_has_government_role(
        request.user, *allowed_roles
    ):
        return HttpResponse("Forbidden", status=403)

    if request.user.is_superuser:
        official_records = models.OfficialLandRecord.objects.select_related(
            "land", "administrative_area"
        ).all()
        parcels = models.GovernmentLandParcel.objects.select_related(
            "administrative_area"
        ).all()
    else:
        allowed_area_ids = area_ids_for_user(
            request.user, roles=allowed_roles
        )
        official_records = models.OfficialLandRecord.objects.select_related(
            "land", "administrative_area"
        ).filter(administrative_area_id__in=allowed_area_ids)
        parcels = models.GovernmentLandParcel.objects.select_related(
            "administrative_area"
        ).filter(administrative_area_id__in=allowed_area_ids)

    land_ids = official_records.values_list("land_id", flat=True)
    allowed_lands = models.Land.objects.filter(pk__in=land_ids).distinct()

    context = {
        "land_records": allowed_lands,
        "parcels": parcels,
        "case_types": [
            ("property", "Property Dispute"),
            ("ownership", "Ownership Dispute"),
            ("inheritance", "Inheritance Dispute"),
            ("boundary", "Boundary Dispute"),
            ("fraud", "Fraud / Forgery"),
            ("transfer", "Transfer Dispute"),
            ("other", "Other"),
        ],
        "errors": [],
        "form_data": {},
    }

    if request.method == "POST":
        data = request.POST
        context["form_data"] = data
        errors = []

        case_number = data.get("case_number", "").strip()
        court_name = data.get("court_name", "").strip()
        case_type = data.get("case_type", "").strip()
        land_id = data.get("land_id", "").strip()
        parcel_id = data.get("parcel_id", "").strip()
        source_reference = data.get("source_reference", "").strip()
        filed_date_raw = data.get("filed_date", "").strip()

        if not case_number or not court_name or not case_type:
            errors.append("Case number, court name and case type are required.")
        if not source_reference:
            errors.append("Official case/source reference is required.")
        if bool(land_id) == bool(parcel_id):
            errors.append("Select exactly one mapped land record or government parcel.")
        if models.LandCourtCase.objects.filter(case_number=case_number).exists():
            errors.append("This case number is already registered.")

        selected_land = None
        selected_parcel = None

        if land_id:
            selected_land = allowed_lands.filter(pk=land_id).first()
            if selected_land is None:
                errors.append("The selected land record is not mapped to your jurisdiction.")
        if parcel_id:
            selected_parcel = parcels.filter(pk=parcel_id).first()
            if selected_parcel is None:
                errors.append("The selected parcel is outside your jurisdiction.")

        allowed_case_types = {
            value for value, label in context["case_types"]
        }
        if case_type not in allowed_case_types:
            errors.append("Invalid case type.")

        filed_date = parse_date(filed_date_raw) if filed_date_raw else None
        if filed_date_raw and filed_date is None:
            errors.append("Filed date must be a valid date.")

        if not errors:
            court_case = models.LandCourtCase(
                case_number=case_number,
                court_name=court_name,
                land=selected_land,
                parcel=selected_parcel,
                case_type=case_type,
                status="pending",
                filed_date=filed_date,
                source_reference=source_reference,
                order_summary=data.get("order_summary", "").strip(),
                notes=data.get("notes", "").strip(),
                created_by=request.user,
            )
            try:
                court_case.full_clean()
                court_case.save()
            except (ValueError, IntegrityError) as exc:
                errors.append("Case could not be saved. Check the case number and linked record.")
            except Exception as exc:
                # Show validation problems without exposing internal details.
                errors.append("Case validation failed. Check all required fields.")

            if not errors:
                messages.success(request, "Court case registered successfully.")
                return redirect(
                    "government-court-case-detail", pk=court_case.pk
                )

        context["errors"] = errors

    return render(request, "dash/government-court-case-create.html", context)


@login_required
def government_court_order_create(request, pk):
    """Record an unverified court order for an accessible case."""
    from django.contrib import messages
    from django.db import IntegrityError
    from django.utils.dateparse import parse_date

    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])

    if not request.user.is_superuser and not user_has_government_role(
        request.user, *COURT_VERIFY_ROLES
    ):
        return HttpResponse("Forbidden", status=403)

    court_case = get_object_or_404(
        _court_cases_visible_to(request.user), pk=pk
    )
    if not _court_case_has_area_access(
        request.user, court_case, roles=COURT_VERIFY_ROLES
    ):
        return HttpResponse("Forbidden", status=403)

    order_types = models.LandCourtOrder._meta.get_field("order_type").choices
    context = {
        "court_case": court_case,
        "order_types": order_types,
        "errors": [],
        "form_data": {},
    }

    if request.method == "POST":
        data = request.POST
        context["form_data"] = data
        errors = []

        order_number = data.get("order_number", "").strip()
        order_type = data.get("order_type", "").strip()
        source_reference = data.get("source_reference", "").strip()
        issued_date_raw = data.get("issued_date", "").strip()
        effective_from_raw = data.get("effective_from", "").strip()
        effective_until_raw = data.get("effective_until", "").strip()

        if not order_number or not source_reference:
            errors.append("Order number and official source reference are required.")
        if models.LandCourtOrder.objects.filter(
            court_case=court_case, order_number=order_number
        ).exists():
            errors.append("This order number is already registered for this case.")

        allowed_order_types = {value for value, label in order_types}
        if order_type not in allowed_order_types:
            errors.append("Select a valid order type.")

        issued_date = parse_date(issued_date_raw) if issued_date_raw else None
        effective_from = (
            parse_date(effective_from_raw) if effective_from_raw else None
        )
        effective_until = (
            parse_date(effective_until_raw) if effective_until_raw else None
        )

        if issued_date is None:
            errors.append("A valid order issue date is required.")
        if issued_date and effective_from and effective_until:
            if effective_until < effective_from:
                errors.append("Effective-until date cannot precede effective-from date.")

        if not errors:
            order = models.LandCourtOrder(
                court_case=court_case,
                order_number=order_number,
                order_type=order_type,
                status="active",
                issued_date=issued_date,
                effective_from=effective_from,
                effective_until=effective_until,
                blocks_transfer=(data.get("blocks_transfer") == "on"),
                source_reference=source_reference,
                notes=data.get("notes", "").strip(),
                document=request.FILES.get("document"),
                recorded_by=request.user,
                is_verified=False,
            )
            try:
                order.full_clean()
                order.save()
                models.LandCourtOrderAuditLog.objects.create(
                    court_order=order,
                    action="recorded",
                    performed_by=request.user,
                    reason="Court order registered through the government portal.",
                    source_reference=source_reference,
                    notes="New order recorded as unverified; official verification is still required.",
                )
            except (ValueError, IntegrityError):
                errors.append("Order could not be saved. Check the order number and fields.")
            except Exception:
                errors.append(
                    "Order registration failed. No success has been reported; check server logs."
                )

            if not errors:
                messages.success(
                    request,
                    "Court order recorded as UNVERIFIED. It cannot restrict transfers until officially verified.",
                )
                return redirect(
                    "government-court-case-detail", pk=court_case.pk
                )

        context["errors"] = errors

    return render(request, "dash/government-court-order-create.html", context)


@login_required
def government_court_case_list(request):
    if not user_has_government_role(request.user, *COURT_VIEW_ROLES):
        return HttpResponse("Forbidden", status=403)

    cases = _court_cases_visible_to(request.user)

    return render(
        request,
        "dash/government-court-cases.html",
        {"court_cases": cases, "can_create_cases": user_has_government_role(request.user, *COURT_VERIFY_ROLES)},
    )


@login_required
def government_court_case_detail(request, pk):
    if not user_has_government_role(request.user, *COURT_VIEW_ROLES):
        return HttpResponse("Forbidden", status=403)

    court_case = get_object_or_404(
        _court_cases_visible_to(request.user).prefetch_related(
            "orders__verified_by",
            "orders__recorded_by",
            "orders__audit_logs__performed_by",
        ),
        pk=pk,
    )

    # Keep the UI permission identical to the verification endpoint:
    # authorized role AND jurisdiction access are both required.
    can_verify_orders = _court_case_has_area_access(
        request.user,
        court_case,
        roles=COURT_VERIFY_ROLES,
    )

    return render(
        request,
        "dash/government-court-case-detail.html",
        {
            "court_case": court_case,
            "can_verify_orders": can_verify_orders,
            "can_manage_orders": can_verify_orders,
        },
    )


@login_required
def verify_government_court_order(request, pk):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])

    order = get_object_or_404(
        models.LandCourtOrder.objects.select_related(
            "court_case",
            "court_case__land",
            "court_case__parcel",
        ),
        pk=pk,
    )

    court_case = order.court_case

    if not _court_case_has_area_access(
        request.user,
        court_case,
        roles=COURT_VERIFY_ROLES,
    ):
        return HttpResponse("Forbidden", status=403)

    reference = request.POST.get(
        "verification_reference", ""
    ).strip()

    confirmed = request.POST.get("confirm_official_source") == "yes"

    if not reference:
        messages.error(
            request,
            "Official verification reference is required.",
        )
        return redirect(
            "government-court-case-detail",
            pk=court_case.pk,
        )

    if len(reference) > 255:
        messages.error(
            request,
            "Verification reference must be 255 characters or fewer.",
        )
        return redirect(
            "government-court-case-detail",
            pk=court_case.pk,
        )

    if not confirmed:
        messages.error(
            request,
            "Confirm that the order was checked against its official source.",
        )
        return redirect(
            "government-court-case-detail",
            pk=court_case.pk,
        )

    import hashlib

    try:
        with transaction.atomic():
            # Re-read the order before changing verification state.
            locked_order = (
                models.LandCourtOrder.objects
                .select_for_update()
                .select_related("court_case")
                .get(pk=pk)
            )

            if locked_order.is_verified:
                messages.warning(
                    request,
                    "This order is already verified. Re-verification is not allowed.",
                )
                return redirect(
                    "government-court-case-detail",
                    pk=court_case.pk,
                )

            # Re-check jurisdiction immediately before saving.
            if not _court_case_has_area_access(
                request.user,
                locked_order.court_case,
                roles=COURT_VERIFY_ROLES,
            ):
                return HttpResponse("Forbidden", status=403)

            document_hash = ""

            if locked_order.document:
                digest = hashlib.sha256()
                locked_order.document.open("rb")
                try:
                    for chunk in locked_order.document.chunks():
                        digest.update(chunk)
                finally:
                    locked_order.document.close()

                document_hash = digest.hexdigest()

            locked_order.is_verified = True
            locked_order.verified_by = request.user
            locked_order.verified_at = timezone.now()
            locked_order.verification_reference = reference
            locked_order.save(
                update_fields=[
                    "is_verified",
                    "verified_by",
                    "verified_at",
                    "verification_reference",
                    "updated_at",
                ]
            )

            models.LandCourtOrderAuditLog.objects.create(
                court_order=locked_order,
                action="verified",
                performed_by=request.user,
                reason="Court order verified against its official source.",
                source_reference=reference,
                document_sha256=document_hash,
                notes=(
                    "Document SHA-256 recorded."
                    if document_hash
                    else "No document file was attached at verification time."
                ),
            )

    except models.LandCourtOrder.DoesNotExist:
        return HttpResponse("Not found", status=404)

    if locked_order.blocks_transfer and locked_order.court_case.land_id:
        from app.chain_freeze import freeze_land
        from app import models as _m
        _land = _m.Land.objects.filter(pk=locked_order.court_case.land_id).first()
        if _land:
            freeze_land(_land, "court order " + locked_order.order_number)
    court_chain_freeze = True  # marker
    messages.success(
        request,
        "Court order verification and audit record saved.",
    )

    return redirect(
        "government-court-case-detail",
        pk=court_case.pk,
    )


@login_required
def update_government_court_order(request, pk):
    """
    Update a verified active court order's status/restriction.
    Every actual change is recorded in the append-only audit log.
    """
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])

    order = get_object_or_404(
        models.LandCourtOrder.objects.select_related(
            "court_case",
            "court_case__land",
            "court_case__parcel",
        ),
        pk=pk,
    )

    court_case = order.court_case

    if not _court_case_has_area_access(
        request.user,
        court_case,
        roles=COURT_VERIFY_ROLES,
    ):
        return HttpResponse("Forbidden", status=403)

    new_status = request.POST.get("status", "").strip()
    new_blocks_transfer = (
        request.POST.get("blocks_transfer") == "yes"
    )
    reason = request.POST.get("reason", "").strip()
    source_reference = request.POST.get(
        "source_reference", ""
    ).strip()
    confirmed = (
        request.POST.get("confirm_official_source") == "yes"
    )

    allowed_statuses = {
        value
        for value, label in models.LandCourtOrder.STATUS_CHOICES
    }

    if new_status not in allowed_statuses:
        messages.error(request, "Invalid court-order status.")
        return redirect(
            "government-court-case-detail",
            pk=court_case.pk,
        )

    if not reason:
        messages.error(
            request,
            "A reason for the court-order change is required.",
        )
        return redirect(
            "government-court-case-detail",
            pk=court_case.pk,
        )

    if len(reason) > 5000:
        messages.error(request, "Reason is too long.")
        return redirect(
            "government-court-case-detail",
            pk=court_case.pk,
        )

    if not source_reference or len(source_reference) > 255:
        messages.error(
            request,
            "A valid official court reference is required.",
        )
        return redirect(
            "government-court-case-detail",
            pk=court_case.pk,
        )

    if not confirmed:
        messages.error(
            request,
            "Confirm that the change was checked against its official source.",
        )
        return redirect(
            "government-court-case-detail",
            pk=court_case.pk,
        )

    try:
        with transaction.atomic():
            locked_order = (
                models.LandCourtOrder.objects
                .select_for_update()
                .select_related("court_case")
                .get(pk=pk)
            )

            # Re-check access immediately before writing.
            if not _court_case_has_area_access(
                request.user,
                locked_order.court_case,
                roles=COURT_VERIFY_ROLES,
            ):
                return HttpResponse("Forbidden", status=403)

            if not locked_order.is_verified:
                messages.error(
                    request,
                    "Only verified court orders can be changed.",
                )
                return redirect(
                    "government-court-case-detail",
                    pk=locked_order.court_case_id,
                )

            # Terminal statuses cannot be reactivated or modified
            # through this endpoint. Record a new official order instead.
            if locked_order.status != "active":
                messages.error(
                    request,
                    "This order is no longer active. "
                    "Its status cannot be reactivated or edited here.",
                )
                return redirect(
                    "government-court-case-detail",
                    pk=locked_order.court_case_id,
                )

            old_status = locked_order.status
            old_blocks_transfer = locked_order.blocks_transfer

            status_changed = old_status != new_status
            restriction_changed = (
                old_blocks_transfer != new_blocks_transfer
            )

            if not status_changed and not restriction_changed:
                messages.warning(
                    request,
                    "No changes were submitted.",
                )
                return redirect(
                    "government-court-case-detail",
                    pk=locked_order.court_case_id,
                )

            locked_order.status = new_status
            locked_order.blocks_transfer = new_blocks_transfer
            locked_order.save(
                update_fields=[
                    "status",
                    "blocks_transfer",
                    "updated_at",
                ]
            )

            if status_changed:
                models.LandCourtOrderAuditLog.objects.create(
                    court_order=locked_order,
                    action="status_changed",
                    performed_by=request.user,
                    reason=reason,
                    source_reference=source_reference,
                    notes=(
                        f"Status changed from {old_status} "
                        f"to {new_status}."
                    ),
                )

            if restriction_changed:
                models.LandCourtOrderAuditLog.objects.create(
                    court_order=locked_order,
                    action="restriction_changed",
                    performed_by=request.user,
                    reason=reason,
                    source_reference=source_reference,
                    notes=(
                        "Transfer restriction changed from "
                        f"{old_blocks_transfer} to "
                        f"{new_blocks_transfer}."
                    ),
                )

    except models.LandCourtOrder.DoesNotExist:
        return HttpResponse("Not found", status=404)

    messages.success(
        request,
        "Court order updated and audit history recorded.",
    )
    return redirect(
        "government-court-case-detail",
        pk=court_case.pk,
    )


@login_required
def identity_verification(request):
    """Record consent and display identity-verification status only."""
    fee_amount = settings.IDENTITY_VERIFICATION_FEE

    if request.method == "POST":
        request_id = request.POST.get("request_id", "").strip()
        role = request.POST.get("role", "").strip().lower()

        if role not in ("buyer", "seller"):
            messages.error(request, "Invalid verification role.")
            return redirect("identity-verification")

        if request.POST.get("consent") != "on":
            messages.error(request, "Consent is required.")
            return redirect("identity-verification")

        eligible = models.Request.objects.filter(
            offer_accept=True
        ).filter(
            Q(sender=request.user) | Q(land__user=request.user)
        ).select_related("sender", "land", "land__user")

        transfer_request = get_object_or_404(eligible, pk=request_id)

        if role == "buyer" and transfer_request.sender_id != request.user.id:
            messages.error(request, "You are not the buyer for this request.")
            return redirect("identity-verification")

        if role == "seller" and transfer_request.land.user_id != request.user.id:
            messages.error(request, "You are not the seller for this request.")
            return redirect("identity-verification")

        verification = models.IdentityVerification.objects.filter(
            transfer_request=transfer_request,
            user=request.user,
            role=role,
        ).first()

        if verification is None:
            verification = models.IdentityVerification(
                transfer_request=transfer_request,
                user=request.user,
                role=role,
                fee_amount=fee_amount,
                consent_recorded_at=timezone.now(),
            )
            # Validate role, fee, and model fields before saving.
            verification.full_clean()
            verification.save()
        elif verification.consent_recorded_at is None:
            verification.consent_recorded_at = timezone.now()
            verification.full_clean()
            verification.save(update_fields=["consent_recorded_at"])

        messages.success(
            request,
            "Consent recorded. Verification and fee payment remain pending; "
            "no payment was taken."
        )
        return redirect("identity-verification")

    requests = models.Request.objects.filter(
        offer_accept=True
    ).filter(
        Q(sender=request.user) | Q(land__user=request.user)
    ).select_related(
        "sender", "land", "land__user"
    ).order_by("-id")

    items = []
    for transfer_request in requests:
        roles = []
        if transfer_request.sender_id == request.user.id:
            roles.append("buyer")
        if transfer_request.land.user_id == request.user.id:
            roles.append("seller")

        for role in roles:
            verification = models.IdentityVerification.objects.filter(
                transfer_request=transfer_request,
                user=request.user,
                role=role,
            ).first()
            items.append({
                "transfer_request": transfer_request,
                "role": role,
                "verification": verification,
            })

    return render(request, "user/identity-verification.html", {
        "items": items,
        "fee_amount": fee_amount,
        "nadra_mock_enabled": settings.NADRA_MOCK_ENABLED,
    })


# =========================================================
# BLOCKCHAIN RECONCILIATION — READ-ONLY GOVERNMENT VIEWS
# =========================================================

BLOCKCHAIN_RECONCILIATION_VIEW_ROLES = (
    "Government Officer",
    "Land Registrar",
    "Auditor",
)


@login_required
def blockchain_reconciliation_incident_list(request):
    """
    Show reconciliation incidents within the user's assigned jurisdiction.

    Government Officer and Land Registrar can view and later manage
    incidents. Auditor access is strictly read-only.
    """
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])

    if not user_has_government_role(
        request.user,
        *BLOCKCHAIN_RECONCILIATION_VIEW_ROLES
    ):
        return HttpResponse("Forbidden", status=403)

    incidents = models.BlockchainReconciliationIncident.objects.all()

    incidents = scope_land_related_queryset(
        incidents,
        request.user,
        "land",
        roles=BLOCKCHAIN_RECONCILIATION_VIEW_ROLES,
    )

    incidents = incidents.select_related(
        "request",
        "land",
        "previous_owner",
        "intended_new_owner",
        "reviewed_by",
    ).order_by("-created_at", "-pk")

    return render(
        request,
        "dash/government-reconciliation-list.html",
        {
            "incidents": incidents,
            "is_reconciliation_auditor": (
                not request.user.is_superuser
                and request.user.groups.filter(name="Auditor").exists()
                and not request.user.groups.filter(
                    name__in=(
                        "Government Officer",
                        "Land Registrar",
                    )
                ).exists()
            ),
        },
    )


BLOCKCHAIN_RECONCILIATION_CLAIM_ROLES = (
    "Government Officer",
    "Land Registrar",
)


def _blockchain_reconciliation_claim_role(user, land_id):
    """
    Return the authorized claim role, or None.

    Claim access requires an actual GO/LR group, an active assignment
    for that role, and jurisdiction access to the land.

    Superusers are deliberately excluded from this action because the
    shared jurisdiction helpers grant them unrestricted access.
    """
    if not user.is_authenticated or user.is_superuser:
        return None

    group_roles = set(
        user.groups.filter(
            name__in=BLOCKCHAIN_RECONCILIATION_CLAIM_ROLES
        ).values_list("name", flat=True)
    )

    for role in BLOCKCHAIN_RECONCILIATION_CLAIM_ROLES:
        if role not in group_roles:
            continue

        has_active_assignment = (
            models.GovernmentStaffAssignment.objects.filter(
                user=user,
                role=role,
                is_active=True,
                administrative_area__is_active=True,
            ).exists()
        )

        if not has_active_assignment:
            continue

        if has_land_area_access(user, land_id, roles=(role,)):
            return role

    return None


@login_required
def blockchain_reconciliation_incident_detail(request, pk):
    """
    Show one incident only when it is within the user's authorized area.

    The scoped queryset intentionally returns 404 for incidents outside
    the user's jurisdiction or without an official area mapping.
    """
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])

    if not user_has_government_role(
        request.user,
        *BLOCKCHAIN_RECONCILIATION_VIEW_ROLES
    ):
        return HttpResponse("Forbidden", status=403)

    incidents = models.BlockchainReconciliationIncident.objects.all()

    incidents = scope_land_related_queryset(
        incidents,
        request.user,
        "land",
        roles=BLOCKCHAIN_RECONCILIATION_VIEW_ROLES,
    )

    incident = get_object_or_404(
        incidents.select_related(
            "request",
            "land",
            "previous_owner",
            "intended_new_owner",
            "reviewed_by",
        ).prefetch_related(
            Prefetch(
                "events",
                queryset=models.BlockchainReconciliationEvent.objects
                .select_related("actor")
                .order_by("created_at", "pk"),
            )
        ),
        pk=pk,
    )

    return render(
        request,
        "dash/government-reconciliation-detail.html",
        {
            "incident": incident,
            "can_claim_reconciliation": (
                incident.status == "pending"
                and _blockchain_reconciliation_claim_role(
                    request.user,
                    incident.land_id,
                ) is not None
            ),
            "is_reconciliation_auditor": (
                not request.user.is_superuser
                and request.user.groups.filter(name="Auditor").exists()
                and not request.user.groups.filter(
                    name__in=(
                        "Government Officer",
                        "Land Registrar",
                    )
                ).exists()
            ),
        },
    )


@login_required
def blockchain_reconciliation_incident_claim(request, pk):
    """
    Claim a pending incident for manual review.

    This action changes only the incident review status and appends
    an immutable audit event. It never changes land ownership or
    blockchain evidence.
    """
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])

    if request.user.is_superuser:
        return HttpResponse("Forbidden", status=403)

    scoped_incidents = scope_land_related_queryset(
        models.BlockchainReconciliationIncident.objects.all(),
        request.user,
        "land",
        roles=BLOCKCHAIN_RECONCILIATION_CLAIM_ROLES,
    )

    # Resolve jurisdiction before attempting the state transition.
    visible_incident = get_object_or_404(scoped_incidents, pk=pk)

    role = _blockchain_reconciliation_claim_role(
        request.user,
        visible_incident.land_id,
    )
    if role is None:
        return HttpResponse("Forbidden", status=403)

    with transaction.atomic():
        # Re-fetch and lock the row to prevent two reviewers claiming
        # the same pending incident concurrently.
        incident = get_object_or_404(
            scoped_incidents.select_for_update(),
            pk=pk,
        )

        # Re-check authorization after acquiring the incident lock.
        role = _blockchain_reconciliation_claim_role(
            request.user,
            incident.land_id,
        )
        if role is None:
            return HttpResponse("Forbidden", status=403)

        # A repeated submission by the current reviewer is harmless.
        if (
            incident.status == "under_review"
            and incident.reviewed_by_id == request.user.id
        ):
            messages.info(
                request,
                "You have already claimed this incident.",
            )
            return redirect(
                "blockchain-reconciliation-incident-detail",
                pk=incident.pk,
            )

        if incident.status != "pending":
            return HttpResponse(
                "This incident is no longer available to claim.",
                status=409,
            )

        incident.status = "under_review"
        incident.reviewed_by = request.user
        incident.reviewed_at = timezone.now()
        incident.save(update_fields=[
            "status",
            "reviewed_by",
            "reviewed_at",
            "updated_at",
        ])

        models.BlockchainReconciliationEvent.objects.create(
            incident=incident,
            actor=request.user,
            actor_role=role,
            action="claimed",
            previous_status="pending",
            new_status="under_review",
            remarks="Incident claimed for manual government review.",
            reference=incident.transaction_hash,
        )

    messages.success(
        request,
        "Incident successfully claimed for manual review.",
    )
    return redirect(
        "blockchain-reconciliation-incident-detail",
        pk=pk,
    )


# ============================================================
# CITIZEN LAND MAP CORRECTION SUBMISSION
# ============================================================

@login_required
def citizen_land_map_correction(request, land_id):
    """
    Allow the owner of a property to submit a map correction request.

    This endpoint never changes the Land geometry. The proposed geometry
    remains pending until the Land Registrar makes the final decision.
    """
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])

    land = get_object_or_404(
        models.Land.objects.select_related("user"),
        pk=land_id,
        user=request.user,
    )

    official_record = (
        models.OfficialLandRecord.objects
        .select_related("administrative_area")
        .filter(land_id=land.pk)
        .first()
    )

    if (
        official_record is None
        or official_record.administrative_area_id is None
        or official_record.administrative_area is None
        or not official_record.administrative_area.is_active
    ):
        messages.error(
            request,
            "A linked official land record with an active administrative "
            "jurisdiction is required before requesting a map correction.",
        )
        return redirect("my-land")

    administrative_area = official_record.administrative_area

    active_request = models.LandMapCorrectionRequest.objects.filter(
        land=land,
        status__in=("pending_patwari", "pending_registrar"),
    ).first()

    if active_request:
        messages.warning(
            request,
            "This property already has an active map correction request.",
        )
        return redirect("my-land")

    def geometry_snapshot(latitude, longitude, boundary):
        return {
            "latitude": str(latitude) if latitude is not None else None,
            "longitude": str(longitude) if longitude is not None else None,
            "boundary_geojson": boundary,
        }

    original_geometry = geometry_snapshot(
        land.latitude,
        land.longitude,
        land.boundary_geojson,
    )

    form_values = {
        "latitude": (
            str(land.latitude) if land.latitude is not None else ""
        ),
        "longitude": (
            str(land.longitude) if land.longitude is not None else ""
        ),
        "boundary_geojson": (
            json.dumps(land.boundary_geojson)
            if land.boundary_geojson else ""
        ),
        "reason": "",
    }

    def render_form(message=None, status=200):
        return render(
            request,
            "user/land-map-correction.html",
            {
                "land": land,
                "administrative_area": administrative_area,
                "form_values": form_values,
                "error_message": message,
            },
            status=status,
        )

    if request.method == "GET":
        return render_form()

    form_values["latitude"] = (
        request.POST.get("latitude") or ""
    ).strip()
    form_values["longitude"] = (
        request.POST.get("longitude") or ""
    ).strip()
    form_values["boundary_geojson"] = (
        request.POST.get("boundary_geojson") or ""
    ).strip()
    form_values["reason"] = (
        request.POST.get("reason") or ""
    ).strip()

    reason = form_values["reason"]

    if not reason:
        return render_form(
            "Please explain why the property map needs correction.",
            status=400,
        )

    if len(reason) > 5000:
        return render_form(
            "The correction reason must not exceed 5,000 characters.",
            status=400,
        )

    try:
        latitude, longitude, boundary = (
            UserAddLand.parse_map_submission(
                form_values["latitude"],
                form_values["longitude"],
                form_values["boundary_geojson"],
            )
        )
    except ValueError as exc:
        return render_form(str(exc), status=400)

    # At least one map component must remain.
    if latitude is None and boundary is None:
        return render_form(
            "A property map must contain a location pin, a boundary, or both.",
            status=400,
        )

    proposed_geometry = geometry_snapshot(
        latitude,
        longitude,
        boundary,
    )

    try:
        with transaction.atomic():
            # Recheck ownership and official jurisdiction inside the
            # transaction before creating the request.
            locked_land = (
                models.Land.objects
                .select_for_update()
                .get(pk=land.pk, user=request.user)
            )

            current_record = (
                models.OfficialLandRecord.objects
                .select_related("administrative_area")
                .filter(land_id=locked_land.pk)
                .first()
            )

            if (
                current_record is None
                or current_record.administrative_area_id is None
                or current_record.administrative_area is None
                or current_record.administrative_area_id
                != administrative_area.pk
                or not current_record.administrative_area.is_active
            ):
                return render_form(
                    "The property's official jurisdiction changed. "
                    "Please reload the property and try again.",
                    status=409,
                )

            locked_geometry = geometry_snapshot(
                locked_land.latitude,
                locked_land.longitude,
                locked_land.boundary_geojson,
            )

            if locked_geometry != original_geometry:
                return render_form(
                    "The property's map changed while you were submitting. "
                    "Please reload the latest map before submitting again.",
                    status=409,
                )

            if models.LandMapCorrectionRequest.objects.filter(
                land=locked_land,
                status__in=("pending_patwari", "pending_registrar"),
            ).exists():
                messages.warning(
                    request,
                    "This property already has an active map correction request.",
                )
                return redirect("my-land")

            models.LandMapCorrectionRequest.objects.create(
                land=locked_land,
                submitted_by=request.user,
                original_geometry=original_geometry,
                proposed_geometry=proposed_geometry,
                reason=reason,
                administrative_area=administrative_area,
                status="pending_patwari",
            )

    except models.Land.DoesNotExist:
        return HttpResponse(status=404)

    except IntegrityError:
        messages.warning(
            request,
            "An active map correction request already exists for this property.",
        )
        return redirect("my-land")

    messages.success(
        request,
        "Your map correction request has been submitted for Patwari inspection. "
        "Your existing property map has not been changed.",
    )
    return redirect("my-land")


def _land_map_geometry_snapshot(land):
    """Return a JSON-safe snapshot of a property's current map geometry."""
    return {
        "latitude": (
            str(land.latitude) if land.latitude is not None else None
        ),
        "longitude": (
            str(land.longitude) if land.longitude is not None else None
        ),
        "boundary_geojson": land.boundary_geojson,
    }


def _land_map_correction_roles(user):
    """Return only the review roles explicitly held by this user."""
    if not getattr(user, "is_authenticated", False):
        return ()

    if user.is_superuser:
        return ("Patwari", "Government Officer", "Land Registrar")

    roles = []
    if user.groups.filter(
        name__in=("Patwari", "Government Officer")
    ).exists():
        roles.extend(("Patwari", "Government Officer"))

    if user.groups.filter(name="Land Registrar").exists():
        roles.append("Land Registrar")

    return tuple(roles)


def _land_map_correction_can_access(user, correction, roles):
    """Require an active jurisdiction and a matching role/area assignment."""
    if (
        correction.administrative_area_id is None
        or correction.administrative_area is None
        or not correction.administrative_area.is_active
    ):
        return False

    if user.is_superuser:
        return True

    if not user.groups.filter(name__in=roles).exists():
        return False

    return has_area_access(
        user,
        correction.administrative_area_id,
        roles=roles,
    )


@login_required
def government_land_map_correction_list(request):
    """Show only map corrections awaiting a stage this officer may review."""
    user = request.user
    if user.is_superuser:
        corrections = models.LandMapCorrectionRequest.objects.filter(
            status__in=("pending_patwari", "pending_registrar"),
            administrative_area__is_active=True,
        )
    else:
        roles = _land_map_correction_roles(user)
        if not roles:
            return HttpResponse(status=403)

        corrections = models.LandMapCorrectionRequest.objects.none()

        if any(role in roles for role in ("Patwari", "Government Officer")):
            patwari_cases = (
                models.LandMapCorrectionRequest.objects.filter(
                    status="pending_patwari",
                    administrative_area__is_active=True,
                )
            )
            patwari_cases = scope_queryset_by_area(
                patwari_cases,
                user,
                area_lookup="administrative_area_id",
                roles=("Patwari", "Government Officer"),
            )
            corrections = corrections | patwari_cases

        if "Land Registrar" in roles:
            registrar_cases = (
                models.LandMapCorrectionRequest.objects.filter(
                    status="pending_registrar",
                    administrative_area__is_active=True,
                )
            )
            registrar_cases = scope_queryset_by_area(
                registrar_cases,
                user,
                area_lookup="administrative_area_id",
                roles=("Land Registrar",),
            )
            corrections = corrections | registrar_cases

    corrections = corrections.select_related(
        "land",
        "submitted_by",
        "administrative_area",
    ).order_by("-created_at", "-pk")

    return render(
        request,
        "dash/land-map-correction-list.html",
        {"corrections": corrections},
    )


@login_required
def government_land_map_correction_detail(request, pk):
    """Review a map correction through Patwari and Registrar stages."""
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])

    correction_model = models.LandMapCorrectionRequest
    user = request.user

    roles = _land_map_correction_roles(user)
    if not roles:
        return HttpResponse(status=403)

    base_queryset = correction_model.objects.select_related(
        "land",
        "submitted_by",
        "administrative_area",
        "patwari_reviewer",
        "registrar_reviewer",
    )

    if user.is_superuser:
        correction = get_object_or_404(base_queryset, pk=pk)
    else:
        correction = get_object_or_404(
            scope_queryset_by_area(
                base_queryset,
                user,
                area_lookup="administrative_area_id",
                roles=roles,
            ),
            pk=pk,
        )

    def stage_roles(status):
        if status == "pending_patwari":
            return ("Patwari", "Government Officer")
        if status == "pending_registrar":
            return ("Land Registrar",)
        return ()

    # Pending requests are visible only to users assigned to the
    # role responsible for their current review stage. For closed
    # requests, retain the existing authorized-role history access.
    access_roles = stage_roles(correction.status) or roles

    if not _land_map_correction_can_access(
        user,
        correction,
        access_roles,
    ):
        return HttpResponse(status=404)

    current_stage_roles = stage_roles(correction.status)

    can_review = bool(
        current_stage_roles
        and (
            user.is_superuser
            or (
                user.groups.filter(name__in=current_stage_roles).exists()
                and has_area_access(
                    user,
                    correction.administrative_area_id,
                    roles=current_stage_roles,
                )
            )
        )
    )

    if request.method == "POST":
        if not can_review:
            return HttpResponse(status=403)

        action = (request.POST.get("action") or "").strip()
        remarks = (request.POST.get("remarks") or "").strip()

        if action == "recommend":
            if correction.status != "pending_patwari":
                messages.error(
                    request,
                    "This request is no longer awaiting Patwari inspection.",
                )
                return redirect(
                    "government-land-map-correction-detail",
                    pk=correction.pk,
                )

            if not remarks:
                messages.error(
                    request,
                    "Enter the Patwari inspection findings before forwarding.",
                )
                return redirect(
                    "government-land-map-correction-detail",
                    pk=correction.pk,
                )

        elif action in ("approve", "reject"):
            if correction.status != "pending_registrar":
                messages.error(
                    request,
                    "This request is not awaiting a Registrar decision.",
                )
                return redirect(
                    "government-land-map-correction-detail",
                    pk=correction.pk,
                )

            if not remarks:
                messages.error(
                    request,
                    "Registrar decision remarks are required.",
                )
                return redirect(
                    "government-land-map-correction-detail",
                    pk=correction.pk,
                )
        else:
            return HttpResponse(status=400)

        try:
            with transaction.atomic():
                locked_correction = (
                    correction_model.objects.select_for_update()
                    .select_related("administrative_area")
                    .get(pk=correction.pk)
                )

                locked_roles = stage_roles(locked_correction.status)

                if not locked_roles:
                    messages.error(
                        request,
                        "This correction has already been decided.",
                    )
                    return redirect(
                        "government-land-map-correction-detail",
                        pk=correction.pk,
                    )

                if not _land_map_correction_can_access(
                    user,
                    locked_correction,
                    locked_roles,
                ):
                    return HttpResponse(status=403)

                if action == "recommend":
                    if locked_correction.status != "pending_patwari":
                        messages.error(
                            request,
                            "The request's review stage has changed.",
                        )
                        return redirect(
                            "government-land-map-correction-detail",
                            pk=correction.pk,
                        )

                    locked_correction.status = "pending_registrar"
                    locked_correction.patwari_reviewer = user
                    locked_correction.patwari_recommendation = remarks
                    locked_correction.patwari_reviewed_at = timezone.now()
                    locked_correction.save(
                        update_fields=[
                            "status",
                            "patwari_reviewer",
                            "patwari_recommendation",
                            "patwari_reviewed_at",
                            "updated_at",
                        ]
                    )
                    messages.success(
                        request,
                        "Patwari findings forwarded to the Land Registrar.",
                    )

                else:
                    if locked_correction.status != "pending_registrar":
                        messages.error(
                            request,
                            "The request's review stage has changed.",
                        )
                        return redirect(
                            "government-land-map-correction-detail",
                            pk=correction.pk,
                        )

                    if action == "reject":
                        locked_correction.status = "rejected"
                        locked_correction.registrar_reviewer = user
                        locked_correction.registrar_decision_remarks = remarks
                        locked_correction.registrar_decided_at = timezone.now()
                        locked_correction.save(
                            update_fields=[
                                "status",
                                "registrar_reviewer",
                                "registrar_decision_remarks",
                                "registrar_decided_at",
                                "updated_at",
                            ]
                        )
                        messages.success(
                            request,
                            "The map correction request has been rejected. "
                            "The property's existing map was not changed.",
                        )

                    else:
                        locked_land = (
                            models.Land.objects.select_for_update()
                            .get(pk=locked_correction.land_id)
                        )

                        current_geometry = _land_map_geometry_snapshot(
                            locked_land
                        )

                        if current_geometry != locked_correction.original_geometry:
                            messages.error(
                                request,
                                "The property's map changed after this request "
                                "was submitted. No geometry was overwritten. "
                                "The request remains pending for investigation.",
                            )
                            return redirect(
                                "government-land-map-correction-detail",
                                pk=correction.pk,
                            )

                        proposed = locked_correction.proposed_geometry
                        if not isinstance(proposed, dict):
                            messages.error(
                                request,
                                "The proposed map data is invalid. "
                                "No changes were made.",
                            )
                            return redirect(
                                "government-land-map-correction-detail",
                                pk=correction.pk,
                            )

                        proposed_boundary = proposed.get("boundary_geojson")
                        try:
                            latitude, longitude, boundary = (
                                UserAddLand.parse_map_submission(
                                    proposed.get("latitude") or "",
                                    proposed.get("longitude") or "",
                                    (
                                        json.dumps(proposed_boundary)
                                        if proposed_boundary is not None
                                        else ""
                                    ),
                                )
                            )
                        except (TypeError, ValueError):
                            messages.error(
                                request,
                                "The proposed geometry failed validation. "
                                "No changes were made.",
                            )
                            return redirect(
                                "government-land-map-correction-detail",
                                pk=correction.pk,
                            )

                        if (
                            latitude is None
                            and longitude is None
                            and boundary is None
                        ):
                            messages.error(
                                request,
                                "A property map must contain a pin or boundary. "
                                "No changes were made.",
                            )
                            return redirect(
                                "government-land-map-correction-detail",
                                pk=correction.pk,
                            )

                        new_geometry = {
                            "latitude": (
                                str(latitude) if latitude is not None else None
                            ),
                            "longitude": (
                                str(longitude) if longitude is not None else None
                            ),
                            "boundary_geojson": boundary,
                        }

                        locked_land.latitude = latitude
                        locked_land.longitude = longitude
                        locked_land.boundary_geojson = boundary
                        locked_land.save(
                            update_fields=[
                                "latitude",
                                "longitude",
                                "boundary_geojson",
                                "updated_at",
                            ]
                        )

                        models.LandMapAuditLog.objects.create(
                            land=locked_land,
                            action="correction_approved",
                            performed_by=user,
                            correction_request=locked_correction,
                            previous_geometry=current_geometry,
                            new_geometry=new_geometry,
                            reason=(
                                "Citizen reason: "
                                + locked_correction.reason
                                + "\nPatwari recommendation: "
                                + locked_correction.patwari_recommendation
                                + "\nRegistrar decision: "
                                + remarks
                            ),
                        )

                        locked_correction.status = "approved"
                        locked_correction.registrar_reviewer = user
                        locked_correction.registrar_decision_remarks = remarks
                        locked_correction.registrar_decided_at = timezone.now()
                        locked_correction.save(
                            update_fields=[
                                "status",
                                "registrar_reviewer",
                                "registrar_decision_remarks",
                                "registrar_decided_at",
                                "updated_at",
                            ]
                        )

                        messages.success(
                            request,
                            "The map correction has been approved. "
                            "The property map and audit history were updated.",
                        )

        except correction_model.DoesNotExist:
            return HttpResponse(status=404)
        except models.Land.DoesNotExist:
            return HttpResponse(status=404)

        if action == "recommend":
            return redirect("government-land-map-correction-list")

        return redirect(
            "government-land-map-correction-detail",
            pk=correction.pk,
        )

    return render(
        request,
        "dash/land-map-correction-detail.html",
        {
            "correction": correction,
            "can_review": can_review,
            "current_stage_roles": current_stage_roles,
        },
    )
