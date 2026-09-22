import json
import random
import os

from web3 import Web3

from django.conf import settings
from django.shortcuts import render, redirect, reverse
from django.views.generic.base import TemplateView
from django.views.generic import ListView
from django.views.generic.edit import CreateView
from django.urls import reverse_lazy
from django.http import HttpResponse, JsonResponse
from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.views import LoginView
from django.contrib.auth import views as auth_views
from django.contrib.auth.views import LoginView

from app import models

from .forms import SignUpForm
from .utils import (
    web3_is_connected,
    deploy,
    upload_property,
    property_detail,
    verify_wallet_address,
    transfer_property,
)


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
        if self.request.user.is_superuser:
            return "/dashboard/"
        return "/user/dashboard/"


# =========================================================
# REGISTER
# =========================================================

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

class Transaction(TemplateView):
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

class TransferContract(TemplateView):
    template_name = 'transfer_contract.html'


# =========================================================
# NEW CONTRACT
# =========================================================

class NewContract(TemplateView):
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

class Dashboard(TemplateView):
    template_name = 'dash/index.html'


# =========================================================
# VERIFY USER
# =========================================================

class VerifyUser(ListView):
    model = models.User
    template_name = 'dash/verify-user.html'

    def get_queryset(self):
        return self.model.objects.filter(is_superuser=False)

    def get(self, request, *args, **kwargs):
        query = self.request.GET.get('q')

        if query:
            self.model.objects.filter(id=query).update(
                is_active=True
            )

        return super(VerifyUser, self).get(
            request,
            *args,
            **kwargs
        )


# =========================================================
# LAND TRANSFER HISTORY
# =========================================================

class LandTransferHistory(ListView):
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
        land = models.Land.objects.get(
            id=land_id,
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

        contract_address = "0xC2091eE79de02dEF8039687e1511bfec15eec1d5"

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

    except Exception as e:
        print("PREPARE LAND UPLOAD ERROR:", e)
        return JsonResponse(
            {"success": False, "error": str(e)},
            status=500
        )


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
        land = models.Land.objects.get(
            id=land_id,
            verfy=False
        )

        owner_wallet = Web3.to_checksum_address(land.user.wallet)
        contract_address = Web3.to_checksum_address(
            "0xC2091eE79de02dEF8039687e1511bfec15eec1d5"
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

        print("=========================================")
        print("METAMASK LAND UPLOAD VERIFIED")
        print("Land ID:", land.id)
        print("Owner:", owner_wallet)
        print("Transaction:", tx_hash)
        print("=========================================")

        return JsonResponse({
            "success": True,
            "tx_hash": tx_hash
        })

    except models.Land.DoesNotExist:
        return JsonResponse(
            {"success": False, "error": "Land not found or already verified."},
            status=404
        )

    except Exception as e:
        print("VERIFY LAND UPLOAD ERROR:", e)
        return JsonResponse(
            {"success": False, "error": str(e)},
            status=500
        )

class VerifyLand(ListView):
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

        contract_address = "0xC2091eE79de02dEF8039687e1511bfec15eec1d5"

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

            print("========== BLOCKCHAIN PRE-CHECK ==========")
            print("Land ID:", land.id)
            print("Django wallet:", land.user.wallet)
            print("Blockchain address:", blockchain_address)
            print("Blockchain owner:", blockchain_owner)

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

                    print("Land already exists on blockchain.")
                    print("Django record synchronized.")

                    return redirect(reverse('verify-land'))

                # Different owner -> do NOT overwrite blockchain data
                messages.error(
                    request,
                    "This land ID already exists on the blockchain with a different owner."
                )

                print("BLOCKCHAIN OWNER CONFLICT")
                print("Expected owner:", land.user.wallet)
                print("Actual owner:", blockchain_owner)

                return redirect(reverse('verify-land'))

            # -------------------------------------------------
            # STEP 3: Property does not exist
            # Send new blockchain transaction
            # -------------------------------------------------
            print("Land does not exist on blockchain.")
            print("Sending new blockchain transaction...")

            result = upload_property(
                seller_wallet,
                contract_address,
                os.environ["GANACHE_PRIVATE_KEY"],
                land.id,
                land.address
            )

            if isinstance(result, Exception):
                messages.error(
                    request,
                    f"Blockchain upload failed: {result}"
                )

                print("Blockchain upload failed:", result)

                return redirect(reverse('verify-land'))

            # -------------------------------------------------
            # STEP 4: Check transaction status
            # -------------------------------------------------
            if result["status"] != 1:
                messages.error(
                    request,
                    "Blockchain transaction failed."
                )

                print("========== BLOCKCHAIN TRANSACTION FAILED ==========")
                print("Transaction result:", result)
                print("Transaction status:", result["status"])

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

            print("========== BLOCKCHAIN UPLOAD SUCCESSFUL ==========")
            print("Transaction:", tx_hash)

        except Exception as e:
            messages.error(
                request,
                f"Blockchain verification error: {e}"
            )

            print("========== BLOCKCHAIN VERIFICATION ERROR ==========")
            print("Error:", e)

        return redirect(reverse('verify-land')) 


# =========================================================
# LAND TRANSFER
# =========================================================

class LandTransfer(ListView):
    template_name = 'dash/land-transfer.html'
    model = models.Request

    def get_queryset(self):
        return self.model.objects.filter(
            payment=True,
            inspector_approval=False,
            offer_accept=True
        )

    def post(self, request, *args, **kwargs):

        request_id = request.POST.get("land_id")

        if not request_id:
            print("No request ID received.")
            return redirect(reverse('land-transfer'))

        try:

            # =================================================
            # STEP 1: GET REQUEST
            # =================================================

            get_request = self.model.objects.get(
                id=request_id,
                payment=True,
                offer_accept=True,
                inspector_approval=False
            )

            # =================================================
            # STEP 2: GET LAND
            # =================================================

            get_land = models.Land.objects.get(
                id=get_request.land_id
            )

            current_owner = get_land.user.wallet
            buyer_wallet = get_request.sender.wallet
            contract_address = get_land.contract_id

            print("=========================================")
            print("LAND TRANSFER STARTED")
            print("Request ID:", get_request.id)
            print("Land ID:", get_land.id)
            print("Current owner:", current_owner)
            print("Buyer wallet:", buyer_wallet)
            print("Contract:", contract_address)
            print("=========================================")

            # =================================================
            # STEP 3: VALIDATE CONTRACT
            # =================================================

            if not contract_address:
                print("ERROR: Land has no contract address.")
                return redirect(reverse('land-transfer'))

            if not current_owner:
                print("ERROR: Current owner wallet missing.")
                return redirect(reverse('land-transfer'))

            if not buyer_wallet:
                print("ERROR: Buyer wallet missing.")
                return redirect(reverse('land-transfer'))

            if current_owner.lower() == buyer_wallet.lower():
                print("ERROR: Buyer is already the owner.")
                return redirect(reverse('land-transfer'))

            # =================================================
            # STEP 4: BLOCKCHAIN TRANSFER
            # =================================================

            print("Sending blockchain transfer...")

            result = transfer_property(
                current_owner,
                contract_address,
                get_land.user.private,
                buyer_wallet,
                get_land.id
            )

            # transfer_property() can return an Exception
            if isinstance(result, Exception):

                print("=========================================")
                print("BLOCKCHAIN TRANSFER FAILED")
                print("Error:", result)
                print("=========================================")

                return redirect(
                    reverse('land-transfer')
                )

            # =================================================
            # STEP 5: CHECK BLOCKCHAIN TRANSACTION STATUS
            # =================================================

            print("Blockchain transaction result:", result)

            if result["status"] != 1:

                print("=========================================")
                print("BLOCKCHAIN TRANSACTION REVERTED")
                print("Status:", result["status"])
                print("=========================================")

                return redirect(
                    reverse('land-transfer')
                )

            # =================================================
            # STEP 6: BLOCKCHAIN SUCCESS
            # ONLY NOW UPDATE DJANGO
            # =================================================

            tx_hash = result["transactionHash"].hex()

            print("=========================================")
            print("BLOCKCHAIN TRANSFER SUCCESSFUL")
            print("Transaction:", tx_hash)
            print("=========================================")

            get_land.user_id = get_request.sender_id
            get_land.for_sell = False
            get_land.save()

            # =================================================
            # STEP 7: COMPLETE REQUEST
            # =================================================

            get_request.inspector_approval = True
            get_request.tx_hash = tx_hash
            get_request.save()

            # =================================================
            # STEP 8: REJECT OTHER REQUESTS
            # =================================================

            models.Request.objects.filter(
                land_id=get_land.id,
                inspector_approval=False,
                offer_reject=False
            ).exclude(
                id=get_request.id
            ).update(
                offer_reject=True,
                status=True
            )

            print("=========================================")
            print("LAND OWNERSHIP TRANSFER COMPLETED")
            print("New owner:", get_request.sender.username)
            print("Transaction:", tx_hash)
            print("=========================================")

        except self.model.DoesNotExist:

            print("Request or related record not found.")

        except Exception as e:

            print("=========================================")
            print("LAND TRANSFER ERROR")
            print("Error:", e)
            print("=========================================")

        return redirect(
            reverse('land-transfer')
        )

# =========================================================
# META MASK OWNERSHIP TRANSFER
# =========================================================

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

        land_request = models.Request.objects.get(
            id=request_id,
            payment=True,
            offer_accept=True,
            inspector_approval=False
        )

        land = land_request.land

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

        return JsonResponse(
            {
                "success": True,
                "request_id": land_request.id,
                "land_id": land.id,
                "seller_wallet": seller_wallet,
                "buyer_wallet": buyer_wallet,
                "contract_address": contract_address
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

    except Exception as e:

        print("PREPARE LAND TRANSFER ERROR:", e)

        return JsonResponse(
            {
                "success": False,
                "error": str(e)
            },
            status=500
        )
# =========================================================
# VERIFY META MASK OWNERSHIP TRANSFER
# =========================================================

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

    try:

        land_request = models.Request.objects.get(
            id=request_id,
            payment=True,
            offer_accept=True,
            inspector_approval=False
        )

        land = land_request.land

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

        transaction = web3.eth.get_transaction(tx_hash)

        # =================================================
        # VERIFY TRANSACTION SENDER
        # =================================================

        if transaction["from"].lower() != seller_wallet.lower():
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

        if not transaction["to"]:
            return JsonResponse(
                {
                    "success": False,
                    "error": "Transaction has no contract recipient."
                },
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
            transaction["input"]
        )

        if function.fn_name != "transfer":
            return JsonResponse(
                {
                    "success": False,
                    "error": "Transaction is not a land transfer transaction."
                },
                status=400
            )

        blockchain_land_id = decoded["_prodID"]
        blockchain_new_owner = decoded["_NewOwner"]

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

        receipt = web3.eth.get_transaction_receipt(
            tx_hash
        )

        if receipt["status"] != 1:
            return JsonResponse(
                {
                    "success": False,
                    "error": "Blockchain transfer transaction failed."
                },
                status=400
            )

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
        # UPDATE DJANGO ONLY AFTER BLOCKCHAIN SUCCESS
        # =================================================

        land.user_id = land_request.sender_id
        land.for_sell = False
        land.save()

        land_request.inspector_approval = True
        land_request.transfer_tx_hash = tx_hash
        land_request.save()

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

        print("=========================================")
        print("META MASK LAND TRANSFER VERIFIED")
        print("Request ID:", land_request.id)
        print("Land ID:", land.id)
        print("Old owner:", seller_wallet)
        print("New owner:", buyer_wallet)
        print("Transfer TX:", tx_hash)
        print("=========================================")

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

    except Exception as e:

        print("META MASK TRANSFER VERIFICATION ERROR:", e)

        return JsonResponse(
            {
                "success": False,
                "error": str(e)
            },
            status=500
        )

# =========================================================
# USER DASHBOARD
# =========================================================

class UserDashboard(TemplateView):
    template_name = 'user/index.html'


# =========================================================
# ADD LAND
# =========================================================

class UserAddLand(TemplateView):
    template_name = 'user/add-land.html'

    def post(self, request):

        area = request.POST.get('area')
        address = request.POST.get('address')
        price = request.POST.get('price')
        survey = request.POST.get('survey')
        document = request.FILES.get('document')

        try:

            my = models.Land(
                user_id=self.request.user.id,
                area=area,
                address=address,
                price=price,
                survey_no=survey,
                document=document
            )

            my.save()

        except Exception as e:

            print("***", e)

            return render(
                self.request,
                'user/add-land.html',
                {
                    'msg': 'error while creating property'
                }
            )

        return redirect(
            reverse('my-land')
        )


# =========================================================
# MY LAND
# =========================================================

class UserMyLand(ListView):
    template_name = 'user/my-land.html'
    model = models.Land

    def get_queryset(self):
        return self.model.objects.filter(
            user_id=self.request.user.id,
            verfy=True
        )

    def get(self, request, *args, **kwargs):
        query = request.GET.get('q')
        status = request.GET.get('s')

        if query and status in ["0", "1"]:
            try:
                land = self.model.objects.get(
                    id=query,
                    user_id=self.request.user.id,
                    verfy=True
                )

                land.for_sell = (status == "1")
                land.save()

            except self.model.DoesNotExist:
                pass

            return redirect(reverse('my-land'))

        return super().get(
            request,
            *args,
            **kwargs
        )


# =========================================================
# LAND GALLERY
# =========================================================

class UserLandGallery(ListView):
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
        print("GALLERY POST DATA:", request.POST)
        print("LOGGED-IN USER:", request.user.username)

        land = request.POST.get('land_id')
        amount = request.POST.get('amount')

        get_land = self.model.objects.get(
            id=land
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

        models.Request.objects.create(
            sender=self.request.user,
            land_id=land,
            amount=amount
        )

        return redirect(
            reverse('land-gellery')
        )


# =========================================================
# RECEIVED REQUESTS
# =========================================================

class UserReceivedRequest(ListView):
    template_name = 'user/my-received-request.html'
    model = models.Request

    def get_queryset(self):

        return self.model.objects.filter(
            land__user=self.request.user,
            status=False
        )

    def get(self, request, *args, **kwargs):

        query_a = self.request.GET.get('a')
        query_r = self.request.GET.get('r')

        # =================================================
        # ACCEPT REQUEST
        # =================================================

        if query_a:

            self.model.objects.filter(
                id=query_a,
                land__user=self.request.user
            ).update(
                offer_accept=True,
                status=True
            )

            return redirect(
                reverse('received-request')
            )

        # =================================================
        # REJECT REQUEST
        # =================================================

        if query_r:

            self.model.objects.filter(
                id=query_r,
                land__user=self.request.user
            ).update(
                offer_reject=True,
                status=True
            )

            return redirect(
                reverse('received-request')
            )

        return super(
            UserReceivedRequest,
            self
        ).get(
            request,
            *args,
            **kwargs
        )


# =========================================================
# SENT REQUESTS
# =========================================================


class UserSentRequest(ListView):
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

            # ---------------------------------------------
            # PAYMENT CONFIRMED
            # ---------------------------------------------
            get_request.payment = True
            get_request.save()

            print("========== PAYMENT COMPLETED ==========")
            print("Request ID:", get_request.id)
            print("Buyer:", request.user.username)
            print("Land ID:", get_request.land_id)
            print("Amount:", get_request.amount)

        except self.model.DoesNotExist:

            print("Payment request not found or unauthorized.")

        return redirect(
            reverse('sent-request')
        )
# =========================================================
# BLOCKCHAIN TEST
# =========================================================

def ind(request):

    try:

        a = property_detail(
            "0xDc70A378e41643347C6a099C123D78566E846b54",
            "0xC2091eE79de02dEF8039687e1511bfec15eec1d5",
            1
        )

        return HttpResponse(a)

    except Exception as e:

        return HttpResponse(
            f"Blockchain error: {e}"
        )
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
                    "amount_wei": str(amount_wei)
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

        transaction = web3.eth.get_transaction(tx_hash)

        # Verify buyer
        if transaction["from"].lower() != buyer_wallet.lower():
            return JsonResponse(
                {
                    "success": False,
                    "error": "Transaction sender does not match buyer wallet."
                },
                status=400
            )

        # Verify seller
        if transaction["to"].lower() != seller_wallet.lower():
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

        if transaction["value"] != expected_amount_wei:
            return JsonResponse(
                {
                    "success": False,
                    "error": "Transaction amount does not match the request amount."
                },
                status=400
            )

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

        # Save only after blockchain verification
        land_request.payment = True
        land_request.tx_hash = tx_hash
        land_request.save()

        print("========== PAYMENT VERIFIED ==========")
        print("Request ID:", land_request.id)
        print("Buyer:", buyer_wallet)
        print("Seller:", seller_wallet)
        print("Amount:", land_request.amount)
        print("Transaction:", tx_hash)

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

    except Exception as e:

        print("PAYMENT VERIFICATION ERROR:", e)

        return JsonResponse(
            {
                "success": False,
                "error": str(e)
            },
            status=500
        )



# =========================================================
# SELLER PENDING LAND TRANSFERS
# =========================================================

class SellerLandTransfer(ListView):
    template_name = 'user/seller-land-transfer.html'
    model = models.Request

    def get_queryset(self):

        print("========== SELLER TRANSFER DEBUG ==========")
        print("Django logged-in user:", self.request.user)
        print("Username:", self.request.user.username)
        print("User ID:", self.request.user.id)
        print("Seller wallet:", self.request.user.wallet)

        qs = self.model.objects.filter(
            land__user=self.request.user,
            payment=True,
            offer_accept=True,
            inspector_approval=False
        )

        print("Pending transfer count:", qs.count())

        for r in qs:
            print(
                "Request:", r.id,
                "| Land:", r.land_id,
                "| Buyer:", r.sender.username
            )

        return qs
