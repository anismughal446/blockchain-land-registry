import json
import solcx
from web3 import Web3
from web3.middleware import geth_poa_middleware
from django.conf import settings


class operation:
    def __init__(self, address, filepath, filename, url, contrectname):
        self.address = address
        self.filepath = filepath
        self.filename = filename
        self.url = url
        self.chain_id = settings.EXPECTED_CHAIN_ID
        self.contrectname = contrectname

    def getspec(self):
        return {
            "language": "Solidity",
            "sources": {
                self.filename: {
                    "urls": [
                        self.filepath
                    ]
                }
            },
            "settings": {
                "optimizer": {
                    "enabled": True
                },
                "outputSelection": {
                    "*": {
                        "*": [
                            "metadata",
                            "evm.bytecode",
                            "abi"
                        ]
                    }
                }
            }
        }

    def _get_web3(self):
        web3 = Web3(Web3.HTTPProvider(self.url))
        web3.middleware_onion.inject(geth_poa_middleware, layer=0)

        if not web3.is_connected():
            raise ConnectionError(
                "Blockchain RPC is not reachable."
            )

        actual_chain_id = web3.eth.chain_id

        if actual_chain_id != settings.EXPECTED_CHAIN_ID:
            raise RuntimeError(
                "Wrong blockchain network: "
                f"expected chain ID {settings.EXPECTED_CHAIN_ID}, "
                f"got {actual_chain_id}."
            )

        return web3

    def _get_contract(self, contract_address):
        with open("contract/abi.json", "r") as openfile:
            abi = json.load(openfile)

        web3 = self._get_web3()

        address = web3.to_checksum_address(contract_address)

        contract = web3.eth.contract(
            address=address,
            abi=abi
        )

        return web3, contract

    def deploy(self):
        solcx.set_solc_version("0.8.19")

        out = solcx.compile_standard(
            self.getspec(),
            allow_paths="."
        )

        abi = out["contracts"][self.filename][self.contrectname]["abi"]

        bytecode = out["contracts"][self.filename][self.contrectname]["evm"]["bytecode"]["object"]

        web3 = self._get_web3()

        nonce = web3.eth.get_transaction_count(self.address)

        temp = web3.eth.contract(
            bytecode=bytecode,
            abi=abi
        )

        txn = temp.constructor().build_transaction({
            "chainId": self.chain_id,
            "gasPrice": web3.eth.gas_price,
            "from": self.address,
            "nonce": nonce,
        })

        txn_hash = web3.eth.send_transaction(txn)

        txn_receipt = web3.eth.wait_for_transaction_receipt(txn_hash)

        return txn_receipt["contractAddress"]

    def getPropertyDetail(self, contrectaddress, id):

        web3, contract = self._get_contract(contrectaddress)

        return contract.functions.propertydetail(id).call()

    def uploadProperty(
        self,
        contrectaddress,
        private_key,
        landid,
        ethaddress,
        landaddress
    ):

        web3, contract = self._get_contract(contrectaddress)

        nonce = web3.eth.get_transaction_count(self.address)

        transaction = contract.functions.uploadproperty(
            landid,
            ethaddress,
            landaddress
        ).build_transaction({
            "chainId": self.chain_id,
            "gasPrice": web3.eth.gas_price,
            "from": self.address,
            "nonce": nonce,
            "gas": 300000
        })

        signed_transaction = web3.eth.account.sign_transaction(
            transaction,
            private_key=private_key
        )

        tx_hash = web3.eth.send_raw_transaction(
            signed_transaction.raw_transaction
        )

        tx_receipt = web3.eth.wait_for_transaction_receipt(
            tx_hash
        )

        return tx_receipt

    def transfer(
        self,
        contrectaddress,
        private_key,
        landid,
        newaddress
    ):

        web3, contract = self._get_contract(contrectaddress)

        nonce = web3.eth.get_transaction_count(self.address)

        transaction = contract.functions.transfer(
            landid,
            newaddress
        ).build_transaction({
            "chainId": self.chain_id,
            "gasPrice": web3.eth.gas_price,
            "from": self.address,
            "nonce": nonce,
            "gas": 300000
        })

        signed_transaction = web3.eth.account.sign_transaction(
            transaction,
            private_key=private_key
        )

        tx_hash = web3.eth.send_raw_transaction(
            signed_transaction.raw_transaction
        )

        tx_receipt = web3.eth.wait_for_transaction_receipt(
            tx_hash
        )

        return tx_receipt


"""Object"""

objDep = operation(
    "0xe286679Bb1BA6BA4AC65538e70606D68Dc15335A",
    "contractfile/sol2.sol",
    "sol2.sol",
    "HTTP://127.0.0.1:7545",
    "Asset"
)

"""Deploy operation"""

# getaddress = objDep.deploy()
# print(getaddress)
