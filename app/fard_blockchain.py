import hashlib

from django.conf import settings
from web3 import Web3

from .utils import get_verified_web3


def get_web3():
    """
    Return an RPC connection after checking connectivity and chain ID.
    """
    return get_verified_web3()


def get_fard_registry_abi():
    return [
        {
            "inputs": [
                {
                    "internalType": "bytes32",
                    "name": "fardId",
                    "type": "bytes32"
                },
                {
                    "internalType": "uint256",
                    "name": "landId",
                    "type": "uint256"
                },
                {
                    "internalType": "bytes32",
                    "name": "documentHash",
                    "type": "bytes32"
                }
            ],
            "name": "registerFard",
            "outputs": [
                {
                    "internalType": "bool",
                    "name": "",
                    "type": "bool"
                }
            ],
            "stateMutability": "nonpayable",
            "type": "function"
        },
        {
            "inputs": [
                {
                    "internalType": "bytes32",
                    "name": "fardId",
                    "type": "bytes32"
                }
            ],
            "name": "revokeFard",
            "outputs": [
                {
                    "internalType": "bool",
                    "name": "",
                    "type": "bool"
                }
            ],
            "stateMutability": "nonpayable",
            "type": "function"
        },
        {
            "inputs": [],
            "name": "contractOwner",
            "outputs": [
                {
                    "internalType": "address",
                    "name": "",
                    "type": "address"
                }
            ],
            "stateMutability": "view",
            "type": "function"
        },
        {
            "inputs": [
                {
                    "internalType": "bytes32",
                    "name": "fardId",
                    "type": "bytes32"
                }
            ],
            "name": "verifyFard",
            "outputs": [
                {
                    "internalType": "uint256",
                    "name": "landId",
                    "type": "uint256"
                },
                {
                    "internalType": "bytes32",
                    "name": "documentHash",
                    "type": "bytes32"
                },
                {
                    "internalType": "address",
                    "name": "issuer",
                    "type": "address"
                },
                {
                    "internalType": "uint256",
                    "name": "issuedAt",
                    "type": "uint256"
                },
                {
                    "internalType": "bool",
                    "name": "revoked",
                    "type": "bool"
                },
                {
                    "internalType": "bool",
                    "name": "exists",
                    "type": "bool"
                }
            ],
            "stateMutability": "view",
            "type": "function"
        },
        {
            "anonymous": False,
            "inputs": [
                {
                    "indexed": True,
                    "internalType": "bytes32",
                    "name": "fardId",
                    "type": "bytes32"
                },
                {
                    "indexed": True,
                    "internalType": "address",
                    "name": "issuer",
                    "type": "address"
                },
                {
                    "indexed": False,
                    "internalType": "uint256",
                    "name": "revokedAt",
                    "type": "uint256"
                }
            ],
            "name": "FardRevoked",
            "type": "event"
        }
    ]



def get_fard_registry():
    """
    Load the configured Fard contract only if valid code is deployed there.
    """
    web3 = get_web3()

    configured_address = settings.FARD_REGISTRY_ADDRESS
    if not Web3.is_address(configured_address):
        raise ValueError("Invalid Fard registry contract address.")

    address = Web3.to_checksum_address(configured_address)

    if not web3.eth.get_code(address):
        raise ValueError("No deployed Fard registry contract at configured address.")

    contract = web3.eth.contract(
        address=address,
        abi=get_fard_registry_abi()
    )

    return web3, contract


def get_authorized_issuer(web3, contract):
    """
    Load the configured signer and ensure it owns the Fard registry.
    """
    if not settings.GANACHE_PRIVATE_KEY:
        raise ValueError("Blockchain signing key is not configured.")

    issuer = web3.eth.account.from_key(settings.GANACHE_PRIVATE_KEY)
    owner = contract.functions.contractOwner().call()

    if issuer.address.lower() != owner.lower():
        raise PermissionError(
            "Configured signing account is not the Fard registry owner."
        )

    return issuer


def make_fard_id(fard_no):
    return Web3.keccak(
        text=str(fard_no)
    )


def calculate_document_hash(file_path):
    sha256 = hashlib.sha256()

    with open(file_path, "rb") as document:
        for chunk in iter(
            lambda: document.read(1024 * 1024),
            b""
        ):
            sha256.update(chunk)

    return sha256.digest()


def calculate_document_hash_hex(file_path):
    return calculate_document_hash(
        file_path
    ).hex()


def register_fard(
    fard_no,
    land_id,
    document_hash
):
    web3, contract = get_fard_registry()

    issuer = get_authorized_issuer(web3, contract)

    fard_id = make_fard_id(fard_no)

    if isinstance(document_hash, str):
        if document_hash.startswith("0x"):
            document_hash = document_hash[2:]

        document_hash = bytes.fromhex(
            document_hash
        )

    if len(document_hash) != 32:
        raise ValueError(
            "document_hash must contain exactly 32 bytes."
        )

    nonce = web3.eth.get_transaction_count(
        issuer.address,
        "pending"
    )

    transaction = contract.functions.registerFard(
        fard_id,
        int(land_id),
        document_hash
    ).build_transaction({
        "chainId": web3.eth.chain_id,
        "from": issuer.address,
        "nonce": nonce,
        "gas": 300000,
        "gasPrice": web3.eth.gas_price,
    })

    signed = issuer.sign_transaction(
        transaction
    )

    tx_hash = web3.eth.send_raw_transaction(
        signed.raw_transaction
    )

    receipt = web3.eth.wait_for_transaction_receipt(
        tx_hash
    )

    return {
        "transactionHash": tx_hash.hex(),
        "status": receipt.status,
        "blockNumber": receipt.blockNumber,
        "gasUsed": receipt.gasUsed,
        "fardId": "0x" + fard_id.hex(),
        "issuer": issuer.address,
    }


def verify_fard(fard_no):
    web3, contract = get_fard_registry()

    fard_id = make_fard_id(fard_no)

    result = contract.functions.verifyFard(
        fard_id
    ).call()

    return {
        "landId": result[0],
        "documentHash": "0x" + result[1].hex(),
        "issuer": result[2],
        "issuedAt": result[3],
        "revoked": result[4],
        "exists": result[5],
    }



def recover_fard_revocation(fard_no):
    """
    Recover an existing on-chain Fard revocation and its transaction hash.

    This function is read-only. It never broadcasts a transaction.
    """
    web3, contract = get_fard_registry()
    fard_id = make_fard_id(fard_no)

    result = contract.functions.verifyFard(
        fard_id
    ).call()

    exists = result[5]
    revoked = result[4]

    if not exists:
        raise ValueError("Fard does not exist on the blockchain.")

    if not revoked:
        return {
            "exists": True,
            "revoked": False,
            "transactionHash": "",
            "blockNumber": None,
            "issuer": "",
            "revokedAt": None,
        }

    event_logs = contract.events.FardRevoked().get_logs(
        fromBlock=0,
        toBlock="latest",
        argument_filters={"fardId": fard_id},
    )

    if not event_logs:
        raise RuntimeError(
            "Blockchain reports this Fard as revoked, "
            "but no matching FardRevoked event was found."
        )

    latest_log = max(
        event_logs,
        key=lambda log: (
            log["blockNumber"],
            log.get("transactionIndex", 0),
        ),
    )

    return {
        "exists": True,
        "revoked": True,
        "transactionHash": Web3.to_hex(
            latest_log["transactionHash"]
        ),
        "blockNumber": latest_log["blockNumber"],
        "issuer": latest_log["args"]["issuer"],
        "revokedAt": latest_log["args"]["revokedAt"],
    }


def revoke_fard(fard_no):
    web3, contract = get_fard_registry()

    issuer = get_authorized_issuer(web3, contract)

    fard_id = make_fard_id(fard_no)

    nonce = web3.eth.get_transaction_count(
        issuer.address,
        "pending"
    )

    transaction = contract.functions.revokeFard(
        fard_id
    ).build_transaction({
        "chainId": web3.eth.chain_id,
        "from": issuer.address,
        "nonce": nonce,
        "gas": 200000,
        "gasPrice": web3.eth.gas_price,
    })

    signed = issuer.sign_transaction(
        transaction
    )

    tx_hash = web3.eth.send_raw_transaction(
        signed.raw_transaction
    )

    receipt = web3.eth.wait_for_transaction_receipt(
        tx_hash
    )

    return {
        "transactionHash": tx_hash.hex(),
        "status": receipt.status,
        "blockNumber": receipt.blockNumber,
        "gasUsed": receipt.gasUsed,
    }
