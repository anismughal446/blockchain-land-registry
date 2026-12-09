// SPDX-License-Identifier: MIT
pragma solidity >=0.8.0 <0.9.0;

contract FardRegistry {

    struct FardRecord {
        uint256 landId;
        bytes32 documentHash;
        address issuer;
        uint256 issuedAt;
        bool revoked;
        bool exists;
    }

    address public contractOwner;

    mapping(bytes32 => FardRecord) private fards;

    event FardRegistered(
        bytes32 indexed fardId,
        uint256 indexed landId,
        bytes32 documentHash,
        address indexed issuer,
        uint256 issuedAt
    );

    event FardRevoked(
        bytes32 indexed fardId,
        address indexed issuer,
        uint256 revokedAt
    );

    modifier onlyOwner() {
        require(
            msg.sender == contractOwner,
            "Only contract owner can perform this action"
        );
        _;
    }

    constructor() {
        contractOwner = msg.sender;
    }

    function registerFard(
        bytes32 fardId,
        uint256 landId,
        bytes32 documentHash
    ) external onlyOwner returns (bool) {

        require(
            !fards[fardId].exists,
            "Fard already registered"
        );

        fards[fardId] = FardRecord(
            landId,
            documentHash,
            msg.sender,
            block.timestamp,
            false,
            true
        );

        emit FardRegistered(
            fardId,
            landId,
            documentHash,
            msg.sender,
            block.timestamp
        );

        return true;
    }

    function revokeFard(
        bytes32 fardId
    ) external onlyOwner returns (bool) {

        require(
            fards[fardId].exists,
            "Fard does not exist"
        );

        require(
            !fards[fardId].revoked,
            "Fard already revoked"
        );

        fards[fardId].revoked = true;

        emit FardRevoked(
            fardId,
            msg.sender,
            block.timestamp
        );

        return true;
    }

    function verifyFard(
        bytes32 fardId
    )
        external
        view
        returns (
            uint256 landId,
            bytes32 documentHash,
            address issuer,
            uint256 issuedAt,
            bool revoked,
            bool exists
        )
    {
        FardRecord memory record = fards[fardId];

        return (
            record.landId,
            record.documentHash,
            record.issuer,
            record.issuedAt,
            record.revoked,
            record.exists
        );
    }
}
