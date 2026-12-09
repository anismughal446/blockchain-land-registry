// SPDX-License-Identifier: MIT
pragma solidity ^0.8.19;

contract LandRegistryV4 {
    struct propertydetails {
        uint256 _prodID;
        address CurrentOwner;
        string _PropertyAddr;
        address[] PrevOwner;
    }
    struct Escrow {
        address buyer;
        address seller;
        uint256 amount;
        uint256 deadline;
        bool active;
    }

    mapping(uint256 => propertydetails) public details;
    mapping(uint256 => bool) public frozen;
    mapping(uint256 => Escrow) public escrows;
    mapping(uint256 => bool) public cleared;
    address public inspector;
    uint256 public constant ESCROW_PERIOD = 7 days;

    event PropertyRegistered(uint256 indexed prodID, address indexed owner);
    event PropertyTransferred(uint256 indexed prodID, address indexed from, address indexed to);
    event PropertyFrozen(uint256 indexed prodID, string reason);
    event PropertyUnfrozen(uint256 indexed prodID);
    event InspectorChanged(address indexed oldInspector, address indexed newInspector);
    event EscrowDeposited(uint256 indexed prodID, address indexed buyer, address indexed seller, uint256 amount);
    event EscrowRefunded(uint256 indexed prodID, address indexed buyer, uint256 amount);

    modifier onlyInspector() {
        require(msg.sender == inspector, "ONLY INSPECTOR");
        _;
    }

    constructor(address _inspector) {
        require(_inspector != address(0), "INVALID INSPECTOR");
        inspector = _inspector;
    }

    function setInspector(address _new) public onlyInspector {
        require(_new != address(0), "INVALID INSPECTOR");
        emit InspectorChanged(inspector, _new);
        inspector = _new;
    }

    function uploadproperty(uint256 _prodID, address _CurrentOwner, string memory _PropertyAddr)
        public onlyInspector returns (bool)
    {
        require(details[_prodID].CurrentOwner == address(0), "LAND ALREADY EXISTS");
        require(_CurrentOwner != address(0), "INVALID OWNER");
        address[] memory array;
        details[_prodID] = propertydetails(_prodID, _CurrentOwner, _PropertyAddr, array);
        emit PropertyRegistered(_prodID, _CurrentOwner);
        return true;
    }

    function freeze(uint256 _prodID, string memory reason) public onlyInspector {
        require(details[_prodID].CurrentOwner != address(0), "NO SUCH LAND");
        frozen[_prodID] = true;
        emit PropertyFrozen(_prodID, reason);
    }

    function unfreeze(uint256 _prodID) public onlyInspector {
        require(frozen[_prodID], "NOT FROZEN");
        frozen[_prodID] = false;
        emit PropertyUnfrozen(_prodID);
    }

    function propertydetail(uint256 _prodID)
        public view
        returns (string memory PROPERTY_ADDRESS, address CURRENT_OWNER, address[] memory PREVIOUS_OWNER)
    {
        return (details[_prodID]._PropertyAddr, details[_prodID].CurrentOwner, details[_prodID].PrevOwner);
    }

    function setCleared(uint256 _prodID, bool v) public onlyInspector {
        cleared[_prodID] = v;
    }

    function deposit(uint256 _prodID, address _seller) public payable {
        require(!frozen[_prodID], "PROPERTY FROZEN");
        require(!escrows[_prodID].active, "ESCROW ALREADY ACTIVE");
        require(details[_prodID].CurrentOwner == _seller, "SELLER IS NOT OWNER");
        require(msg.sender != _seller, "BUYER IS SELLER");
        require(msg.value > 0, "NO PAYMENT");
        escrows[_prodID] = Escrow(msg.sender, _seller, msg.value, block.timestamp + ESCROW_PERIOD, true);
        emit EscrowDeposited(_prodID, msg.sender, _seller, msg.value);
    }

    function confirmTransfer(uint256 _prodID) public {
        Escrow memory e = escrows[_prodID];
        require(e.active, "NO ESCROW");
        require(!frozen[_prodID], "PROPERTY FROZEN");
        require(cleared[_prodID], "NOT CLEARED BY INSPECTOR");
        require(msg.sender == e.seller, "ONLY SELLER");
        require(details[_prodID].CurrentOwner == e.seller, "SELLER IS NOT OWNER");
        delete escrows[_prodID];
        cleared[_prodID] = false;
        details[_prodID].PrevOwner.push(e.seller);
        details[_prodID].CurrentOwner = e.buyer;
        emit PropertyTransferred(_prodID, e.seller, e.buyer);
        (bool ok, ) = payable(e.seller).call{value: e.amount}("");
        require(ok, "PAYOUT FAILED");
    }

    function refund(uint256 _prodID) public {
        Escrow memory e = escrows[_prodID];
        require(e.active, "NO ESCROW");
        require(
            msg.sender == inspector ||
            msg.sender == e.seller ||
            (msg.sender == e.buyer && block.timestamp >= e.deadline),
            "NOT ALLOWED YET"
        );
        delete escrows[_prodID];
        emit EscrowRefunded(_prodID, e.buyer, e.amount);
        (bool ok, ) = payable(e.buyer).call{value: e.amount}("");
        require(ok, "REFUND FAILED");
    }
}
