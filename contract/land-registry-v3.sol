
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
