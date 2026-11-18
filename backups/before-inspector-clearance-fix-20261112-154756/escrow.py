import json
import logging

from django.conf import settings
from web3 import Web3

logger = logging.getLogger(__name__)


def enabled():
    return getattr(settings, "ESCROW_ENABLED", False)


def _ct(addr):
    w3 = Web3(Web3.HTTPProvider(settings.GANACHE_URL))
    abi = json.load(open("contract/abi.json"))
    return w3, w3.eth.contract(address=w3.to_checksum_address(addr), abi=abi)


def confirm_calldata(land):
    _, ct = _ct(land.contract_id)
    return ct.encodeABI(fn_name="confirmTransfer", args=[land.id])


def pay_extra(land_request, seller_wallet):
    if not enabled():
        return {}
    land = land_request.land
    w3, ct = _ct(land.contract_id)
    data = ct.encodeABI(fn_name="deposit",
                        args=[land.id, w3.to_checksum_address(seller_wallet)])
    return {"to": land.contract_id, "data": data}


def set_cleared(land):
    """Inspector marks the land as cleared. Returns True/False, never raises."""
    try:
        from app.chain_freeze import _send, _contract
        _, ct = _contract()
        return bool(_send(ct.functions.setCleared(land.id, True)))
    except Exception:
        logger.exception("setCleared failed land_id=%s", land.id)
        return False


def payment_error(tx, land_request, seller_wallet):
    """Return an error string if the payment tx is not a valid deposit."""
    if not enabled():
        return None
    land = land_request.land
    try:
        w3, ct = _ct(land.contract_id)
        fn, args = ct.decode_function_input(tx["input"])
    except Exception:
        return "Payment is not a valid escrow deposit."
    if fn.fn_name != "deposit":
        return "Payment must be an escrow deposit."
    if int(args["_prodID"]) != int(land.id):
        return "Deposit is for a different land."
    if args["_seller"].lower() != seller_wallet.lower():
        return "Deposit names a different seller."
    return None
