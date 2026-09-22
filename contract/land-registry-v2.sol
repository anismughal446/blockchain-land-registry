pragma solidity >=0.4.22 <0.9.0;

contract LandRegistryV2 {

    struct propertydetails {
        uint256 _prodID;
        address CurrentOwner;
        string _PropertyAddr;
        address[] PrevOwner;
    }

    mapping(uint256 => propertydetails) public details;

    address public inspector;

    modifier onlyInspector() {
        require(
            msg.sender == inspector,
            "ONLY INSPECTOR CAN VERIFY LAND"
        );
        _;
    }

    constructor(address _inspector) {
        require(
            _inspector != address(0),
            "INVALID INSPECTOR"
        );
        inspector = _inspector;
    }

    function uploadproperty(
        uint256 _prodID,
        address _CurrentOwner,
        string memory _PropertyAddr
    )
        public
        onlyInspector
        returns (bool)
    {
        require(
            details[_prodID].CurrentOwner == address(0),
            "LAND ALREADY EXISTS"
        );

        require(
            _CurrentOwner != address(0),
            "INVALID OWNER"
        );

        address[] memory array;

        details[_prodID] = propertydetails(
            _prodID,
            _CurrentOwner,
            _PropertyAddr,
            array
        );

        return true;
    }

    function transfer(
        uint256 _prodID,
        address _NewOwner
    )
        public
        returns (bool)
    {
        require(
            details[_prodID].CurrentOwner == msg.sender,
            "YOU ARE NOT THE OWNER OF THIS PROPERTY"
        );

        require(
            _NewOwner != address(0),
            "INVALID NEW OWNER"
        );

        require(
            details[_prodID].CurrentOwner != _NewOwner,
            "ALREADY THE OWNER"
        );

        details[_prodID].PrevOwner.push(
            details[_prodID].CurrentOwner
        );

        details[_prodID].CurrentOwner = _NewOwner;

        return true;
    }

    function propertydetail(uint256 _prodID)
        public
        view
        returns (
            string memory PROPERTY_ADDRESS,
            address CURRENT_OWNER,
            address[] memory PREVIOUS_OWNER
        )
    {
        return (
            details[_prodID]._PropertyAddr,
            details[_prodID].CurrentOwner,
            details[_prodID].PrevOwner
        );
    }
}
