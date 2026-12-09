from unittest.mock import Mock, patch

from django.test import SimpleTestCase

from app.fard_blockchain import (
    make_fard_id,
    recover_fard_revocation,
)


class FardBlockchainRecoveryTests(SimpleTestCase):

    def setUp(self):
        self.web3 = Mock()
        self.contract = Mock()

        self.fard_no = "TEST-FARD-RECOVERY-001"
        self.fard_id = make_fard_id(self.fard_no)

        self.event = self.contract.events.FardRevoked.return_value

    def test_unrevoked_fard_does_not_search_event_logs(self):
        self.contract.functions.verifyFard.return_value.call.return_value = (
            10,
            b"\x11" * 32,
            "0x1234567890123456789012345678901234567890",
            1000,
            False,
            True,
        )

        with patch(
            "app.fard_blockchain.get_fard_registry",
            return_value=(self.web3, self.contract),
        ):
            result = recover_fard_revocation(self.fard_no)

        self.assertTrue(result["exists"])
        self.assertFalse(result["revoked"])
        self.assertEqual(result["transactionHash"], "")
        self.event.get_logs.assert_not_called()

    def test_revoked_fard_recovers_transaction_hash_from_event(self):
        transaction_hash = bytes.fromhex("ab" * 32)
        issuer = "0x1234567890123456789012345678901234567890"

        self.contract.functions.verifyFard.return_value.call.return_value = (
            10,
            b"\x11" * 32,
            issuer,
            1000,
            True,
            True,
        )

        self.event.get_logs.return_value = [
            {
                "transactionHash": transaction_hash,
                "blockNumber": 42,
                "transactionIndex": 0,
                "args": {
                    "issuer": issuer,
                    "revokedAt": 2000,
                },
            }
        ]

        with patch(
            "app.fard_blockchain.get_fard_registry",
            return_value=(self.web3, self.contract),
        ):
            result = recover_fard_revocation(self.fard_no)

        self.assertTrue(result["exists"])
        self.assertTrue(result["revoked"])
        self.assertEqual(
            result["transactionHash"],
            "0x" + transaction_hash.hex(),
        )
        self.assertEqual(result["blockNumber"], 42)
        self.assertEqual(result["issuer"], issuer)
        self.assertEqual(result["revokedAt"], 2000)

        self.event.get_logs.assert_called_once_with(
            fromBlock=0,
            toBlock="latest",
            argument_filters={"fardId": self.fard_id},
        )

    def test_missing_fard_raises_value_error(self):
        self.contract.functions.verifyFard.return_value.call.return_value = (
            0,
            b"\x00" * 32,
            "0x0000000000000000000000000000000000000000",
            0,
            False,
            False,
        )

        with patch(
            "app.fard_blockchain.get_fard_registry",
            return_value=(self.web3, self.contract),
        ):
            with self.assertRaisesMessage(
                ValueError,
                "Fard does not exist on the blockchain.",
            ):
                recover_fard_revocation(self.fard_no)

        self.event.get_logs.assert_not_called()

    def test_revoked_fard_without_event_raises_runtime_error(self):
        self.contract.functions.verifyFard.return_value.call.return_value = (
            10,
            b"\x11" * 32,
            "0x1234567890123456789012345678901234567890",
            1000,
            True,
            True,
        )

        self.event.get_logs.return_value = []

        with patch(
            "app.fard_blockchain.get_fard_registry",
            return_value=(self.web3, self.contract),
        ):
            with self.assertRaisesMessage(
                RuntimeError,
                "Blockchain reports this Fard as revoked",
            ):
                recover_fard_revocation(self.fard_no)
