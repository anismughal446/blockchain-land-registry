import json
import logging

from django.conf import settings
from web3 import Web3

logger = logging.getLogger(__name__)


def _contract():
    w3 = Web3(Web3.HTTPProvider(settings.GANACHE_URL))
    if not w3.is_connected():
        raise ConnectionError("chain not reachable")
    abi = json.load(open("contract/abi.json"))
    addr = w3.to_checksum_address(settings.CONTRACT_ADDRESS)
    return w3, w3.eth.contract(address=addr, abi=abi)


def _send(fn):
    w3, _ = _contract()
    acct = w3.eth.account.from_key(settings.GANACHE_PRIVATE_KEY)
    tx = fn.build_transaction({
        "from": acct.address,
        "nonce": w3.eth.get_transaction_count(acct.address),
        "gasPrice": w3.eth.gas_price,
        "chainId": settings.EXPECTED_CHAIN_ID,
        "gas": 200000,
    })
    signed = acct.sign_transaction(tx)
    rc = w3.eth.wait_for_transaction_receipt(
        w3.eth.send_raw_transaction(signed.raw_transaction))
    return rc["status"] == 1


def _on_chain(land_id):
    _, ct = _contract()
    return ct.functions.propertydetail(land_id).call()[1] != \
        "0x0000000000000000000000000000000000000000"


def freeze_land(land, reason):
    """Freeze on chain. Never raises; returns True/False/None(skipped)."""
    try:
        _, ct = _contract()
        if not _on_chain(land.id):
            return None
        if ct.functions.frozen(land.id).call():
            return True
        return _send(ct.functions.freeze(land.id, reason[:100]))
    except Exception:
        logger.exception("chain freeze failed land_id=%s", land.id)
        return False


def unfreeze_land(land):
    try:
        _, ct = _contract()
        if not _on_chain(land.id) or not ct.functions.frozen(land.id).call():
            return None
        return _send(ct.functions.unfreeze(land.id))
    except Exception:
        logger.exception("chain unfreeze failed land_id=%s", land.id)
        return False
