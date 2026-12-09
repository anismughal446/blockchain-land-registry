// SPDX-License-Identifier: MIT
pragma solidity ^0.8.19;

contract LandRegistryV3 {
    struct propertydetails {
        uint256 _prodID;
        address CurrentOwner;
        string _PropertyAddr;
        address[] PrevOwner;
    }

    mapping(uint256 => propertydetails) public details;
    mapping(uint256 => bool) public frozen;
    address public inspector;

    event PropertyRegistered(uint256 indexed prodID, address indexed owner);
    event PropertyTransferred(uint256 indexed prodID, address indexed from, address indexed to);
    event PropertyFrozen(uint256 indexed prodID, string reason);
    event PropertyUnfrozen(uint256 indexed prodID);
    event InspectorChanged(address indexed oldInspector, address indexed newInspector);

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

    function transfer(uint256 _prodID, address _NewOwner) public returns (bool) {
        require(!frozen[_prodID], "PROPERTY FROZEN");
        require(details[_prodID].CurrentOwner == msg.sender, "YOU ARE NOT THE OWNER OF THIS PROPERTY");
        require(_NewOwner != address(0), "INVALID NEW OWNER");
        require(details[_prodID].CurrentOwner != _NewOwner, "ALREADY THE OWNER");
        details[_prodID].PrevOwner.push(msg.sender);
        details[_prodID].CurrentOwner = _NewOwner;
        emit PropertyTransferred(_prodID, msg.sender, _NewOwner);
        return true;
    }

    function propertydetail(uint256 _prodID)
        public view
        returns (string memory PROPERTY_ADDRESS, address CURRENT_OWNER, address[] memory PREVIOUS_OWNER)
    {
        return (details[_prodID]._PropertyAddr, details[_prodID].CurrentOwner, details[_prodID].PrevOwner);
    }
}
