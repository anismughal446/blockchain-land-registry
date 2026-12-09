from django.conf import settings
from web3 import Web3
from hexbytes import HexBytes

from .blockchain_v3 import (
    get_web3,
    upload_property as upload_property_v3,
    get_property_detail as get_property_detail_v3,
)


CONTRACT_ADDRESS = settings.CONTRACT_ADDRESS


def get_verified_web3():
    """
    Connect to the configured RPC and verify the expected chain ID.
    """
    return get_web3(settings.GANACHE_URL)


def web3_is_connected():
    try:
        get_verified_web3()
        return True
    except Exception:
        return False


def verify_wallet_address(walletId):
    try:
        web3 = get_verified_web3()
        return web3.is_address(walletId)
    except Exception:
        return False


def deploy(walletId):
    """
    Legacy automatic deployment is disabled.

    The LandRegistryV3 contract is already deployed.
    Deployment must be performed explicitly through the
    dedicated deployment workflow.
    """
    raise RuntimeError(
        "Legacy deployment is disabled. "
        "Use the explicit LandRegistryV3 deployment workflow."
    )


def upload_property(
    ownerWallet,
    contractId,
    privateKey,
    landId,
    landAddress
):
    """
    Register a land record through LandRegistryV3.

    The inspector signs the transaction.
    ownerWallet remains the registered property owner.

    Return format is compatible with the existing VerifyLand view.
    """
    if not Web3.is_address(ownerWallet):
        raise ValueError("Invalid property owner wallet address.")

    if not Web3.is_address(contractId):
        raise ValueError("Invalid LandRegistryV3 contract address.")

    result = upload_property_v3(
        contract_address=Web3.to_checksum_address(contractId),
        land_id=int(landId),
        owner_wallet=Web3.to_checksum_address(ownerWallet),
        property_address=str(landAddress),
        rpc_url=settings.GANACHE_URL,
        private_key=privateKey,
    )

    return {
        "status": 1,
        "transactionHash": HexBytes(result["transaction_hash"]),
        "blockNumber": result["block_number"],
        "landId": result["land_id"],
        "owner": result["owner"],
        "propertyAddress": result["property_address"],
    }


def property_detail(
    ownerWallet,
    contractId,
    landId
):
    """
    Read a property from LandRegistryV3.

    Preserve the legacy tuple interface:
    (property_address, current_owner, previous_owners)
    """
    if not Web3.is_address(contractId):
        raise ValueError("Invalid LandRegistryV3 contract address.")

    result = get_property_detail_v3(
        contract_address=Web3.to_checksum_address(contractId),
        land_id=int(landId),
        rpc_url=settings.GANACHE_URL,
    )

    return (
        result["property_address"],
        result["current_owner"],
        result["previous_owners"],
    )


def transfer_property(
    firstOwnerWallet,
    contractId,
    privateKey,
    buyerWallet,
    landId
):
    """
    Legacy private-key transfer is disabled.

    Ownership transfers must use the existing MetaMask workflow,
    followed by backend transaction verification.
    """
    raise RuntimeError(
        "Legacy transfer helper is disabled. "
        "Use the MetaMask land-transfer workflow."
    )
