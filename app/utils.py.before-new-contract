from django.conf import settings
from web3 import Web3
from .contract import operation


CONTRACT_ADDRESS = "0x807d73c8b705D9d4677213BadaE4021003848872"


def web3_is_connected():
    provider = Web3.HTTPProvider(settings.GANACHE_URL)
    web3 = Web3(provider)
    return web3.is_connected()


def verify_wallet_address(walletId):
    provider = Web3.HTTPProvider(settings.GANACHE_URL)
    web3 = Web3(provider)
    return web3.is_address(walletId)


def deploy(walletId):
    contract_creation = operation(
        walletId,
        "contract/land-registry.sol",
        "land-registry.sol",
        settings.GANACHE_URL,
        "property"
    )

    contract_deployed = contract_creation.deploy()

    return contract_deployed


def upload_property(
    ownerWallet,
    contractId,
    privateKey,
    landId,
    landAddress
):
    upload = operation(
        ownerWallet,
        "contract/land-registry.sol",
        "land-registry.sol",
        settings.GANACHE_URL,
        "property"
    )

    try:
        return upload.uploadProperty(
            contractId,
            privateKey,
            landId,
            ownerWallet,
            landAddress
        )
    except Exception as e:
        return e


def property_detail(
    ownerWallet,
    contractId,
    landId
):
    get_property_detail = operation(
        ownerWallet,
        "contract/land-registry.sol",
        "land-registry.sol",
        settings.GANACHE_URL,
        "property"
    )

    value = get_property_detail.getPropertyDetail(
        contractId,
        landId
    )

    return value


def transfer_property(
    firstOwnerWallet,
    contractId,
    privateKey,
    buyerWallet,
    landId
):
    make_transfer = operation(
        firstOwnerWallet,
        "contract/land-registry.sol",
        "land-registry.sol",
        settings.GANACHE_URL,
        "property"
    )

    try:
        result = make_transfer.transfer(
            contractId,
            privateKey,
            landId,
            buyerWallet
        )
    except Exception as e:
        result = e

    return result
