import json
from pathlib import Path

import solcx
from web3 import Web3
from django.conf import settings


BASE_DIR = Path(__file__).resolve().parent.parent

LAND_CONTRACT_FILE = BASE_DIR / "contract" / "land-registry-v3.sol"
FARD_CONTRACT_FILE = BASE_DIR / "contract" / "fard-registry.sol"


def get_web3(rpc_url=None):
    url = rpc_url or settings.GANACHE_URL
    w3 = Web3(Web3.HTTPProvider(url, request_kwargs={"timeout": 15}))

    if not w3.is_connected():
        raise ConnectionError("Cannot connect to Ganache RPC.")

    expected_chain = int(settings.EXPECTED_CHAIN_ID)

    if w3.eth.chain_id != expected_chain:
        raise ValueError(
            "Wrong chain ID: expected {}, received {}".format(
                expected_chain, w3.eth.chain_id
            )
        )

    return w3


def get_signer(w3, private_key=None):
    key = private_key or settings.GANACHE_PRIVATE_KEY

    if not key:
        raise ValueError("Blockchain signing key is not configured.")

    account = w3.eth.account.from_key(key)
    return account


def compile_contract(source_path, contract_name):
    source_path = Path(source_path)

    if not source_path.is_file():
        raise FileNotFoundError(str(source_path))

    solcx.set_solc_version("0.8.19")

    standard_input = {
        "language": "Solidity",
        "sources": {
            source_path.name: {
                "content": source_path.read_text()
            }
        },
        "settings": {
            "outputSelection": {
                "*": {
                    "*": ["abi", "evm.bytecode.object"]
                }
            }
        }
    }

    compiled = solcx.compile_standard(standard_input)

    errors = [
        item for item in compiled.get("errors", [])
        if item.get("severity") == "error"
    ]

    if errors:
        messages = "\n".join(item.get("formattedMessage", "") for item in errors)
        raise RuntimeError("Solidity compilation failed:\n" + messages)

    artifact = compiled["contracts"][source_path.name][contract_name]

    bytecode = artifact["evm"]["bytecode"]["object"]

    if not bytecode:
        raise RuntimeError("Compiled contract has empty bytecode.")

    return artifact["abi"], bytecode


def sign_and_send(w3, account, transaction):
    signed = account.sign_transaction(transaction)

    raw_transaction = getattr(
        signed, "raw_transaction",
        getattr(signed, "rawTransaction", None)
    )

    if raw_transaction is None:
        raise RuntimeError("Could not obtain signed transaction bytes.")

    tx_hash = w3.eth.send_raw_transaction(raw_transaction)
    receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)

    if receipt["status"] != 1:
        raise RuntimeError("Blockchain transaction failed.")

    return tx_hash.hex(), receipt


def deploy_land_registry(rpc_url=None, private_key=None):
    w3 = get_web3(rpc_url)
    account = get_signer(w3, private_key)

    abi, bytecode = compile_contract(
        LAND_CONTRACT_FILE,
        "LandRegistryV3"
    )

    factory = w3.eth.contract(abi=abi, bytecode=bytecode)

    transaction = factory.constructor(
        Web3.to_checksum_address(account.address)
    ).build_transaction({
        "from": account.address,
        "chainId": w3.eth.chain_id,
        "nonce": w3.eth.get_transaction_count(account.address, "pending"),
        "gasPrice": w3.eth.gas_price,
    })

    transaction["gas"] = int(transaction["gas"] * 1.20)

    tx_hash, receipt = sign_and_send(w3, account, transaction)

    contract_address = receipt.get("contractAddress")

    if not contract_address:
        raise RuntimeError("Deployment receipt has no contract address.")

    contract_address = Web3.to_checksum_address(contract_address)

    if not w3.eth.get_code(contract_address):
        raise RuntimeError("Deployment completed but contract code is missing.")

    return {
        "address": contract_address,
        "transaction_hash": tx_hash,
        "block_number": receipt["blockNumber"],
        "deployer": account.address,
        "chain_id": w3.eth.chain_id,
    }


def load_land_registry(contract_address, rpc_url=None):
    w3 = get_web3(rpc_url)

    address = Web3.to_checksum_address(contract_address)

    if not w3.eth.get_code(address):
        raise ValueError("No deployed contract code at this address.")

    abi, _ = compile_contract(
        LAND_CONTRACT_FILE,
        "LandRegistryV3"
    )

    return w3, w3.eth.contract(address=address, abi=abi)


def upload_property(
    contract_address,
    land_id,
    owner_wallet,
    property_address,
    rpc_url=None,
    private_key=None
):
    w3 = get_web3(rpc_url)
    account = get_signer(w3, private_key)

    address = Web3.to_checksum_address(contract_address)
    owner = Web3.to_checksum_address(owner_wallet)

    if not w3.eth.get_code(address):
        raise ValueError("LandRegistryV3 is not deployed at this address.")

    abi, _ = compile_contract(
        LAND_CONTRACT_FILE,
        "LandRegistryV3"
    )

    contract = w3.eth.contract(address=address, abi=abi)

    inspector = contract.functions.inspector().call()

    if inspector.lower() != account.address.lower():
        raise PermissionError(
            "Signing account is not the configured contract inspector."
        )

    transaction = contract.functions.uploadproperty(
        int(land_id),
        owner,
        str(property_address)
    ).build_transaction({
        "from": account.address,
        "chainId": w3.eth.chain_id,
        "nonce": w3.eth.get_transaction_count(account.address, "pending"),
        "gasPrice": w3.eth.gas_price,
    })

    transaction["gas"] = int(transaction["gas"] * 1.20)

    tx_hash, receipt = sign_and_send(w3, account, transaction)

    property_data = contract.functions.propertydetail(int(land_id)).call()

    if property_data[1].lower() != owner.lower():
        raise RuntimeError("Property owner verification failed after upload.")

    return {
        "transaction_hash": tx_hash,
        "block_number": receipt["blockNumber"],
        "land_id": int(land_id),
        "owner": property_data[1],
        "property_address": property_data[0],
    }


def get_property_detail(contract_address, land_id, rpc_url=None):
    w3, contract = load_land_registry(contract_address, rpc_url)

    result = contract.functions.propertydetail(int(land_id)).call()

    return {
        "property_address": result[0],
        "current_owner": result[1],
        "previous_owners": list(result[2]),
    }
