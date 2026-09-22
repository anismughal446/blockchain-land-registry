# Blockchain Land Registry

A Django-based **Blockchain Land Registry System** that provides a web interface for managing land/property records and uses **Ethereum-compatible smart contracts** to store and verify property ownership information on a blockchain network.

The project combines **Django, Solidity, Web3.py, Ganache, and MetaMask** to demonstrate how blockchain technology can be integrated with a traditional web application for secure and verifiable land records.

## Features

* User registration and authentication
* Land/property registration
* Land ownership management
* Property verification using blockchain
* Blockchain transaction integration through Web3.py
* Ethereum-compatible Solidity smart contract
* Property ownership and previous-owner tracking
* Land transfer functionality
* Property buying/selling workflow
* User requests and offers
* Inspector/verification workflow
* MetaMask wallet integration
* Django-based web dashboard
* Local blockchain development using Ganache

## Technology Stack

### Backend

* Python 3.8
* Django 4.1.3
* Web3.py
* SQLite
* python-dotenv

### Blockchain

* Solidity
* Ethereum-compatible smart contract
* Ganache 7.9.2
* Web3.py
* MetaMask
* Chain ID: `1337`

### Frontend

* HTML
* CSS
* JavaScript
* Bootstrap
* SB Admin 2 dashboard template

### Development Tools

* Git
* GitHub
* Linux/Ubuntu
* Python Virtual Environment

## Project Architecture

```text
                     ┌──────────────────────┐
                     │       Browser        │
                     │ HTML/CSS/JavaScript  │
                     └──────────┬───────────┘
                                │
                                ▼
                     ┌──────────────────────┐
                     │       Django         │
                     │   Web Application    │
                     └──────────┬───────────┘
                                │
                    ┌───────────┴───────────┐
                    │                       │
                    ▼                       ▼
             ┌──────────────┐       ┌──────────────┐
             │   SQLite DB  │       │   Web3.py    │
             │ Application  │       │ Blockchain   │
             │    Data      │       │ Integration  │
             └──────────────┘       └──────┬───────┘
                                           │
                                           ▼
                                  ┌──────────────────┐
                                  │     Ganache      │
                                  │ Local Ethereum   │
                                  │     Network      │
                                  └────────┬─────────┘
                                           │
                                           ▼
                                  ┌──────────────────┐
                                  │ Solidity Smart   │
                                  │    Contract      │
                                  │  Land Registry   │
                                  └──────────────────┘
```

## Repository Structure

```text
BlockChainApp-working/
│
├── app/
│   ├── migrations/
│   ├── templates/
│   ├── static/
│   ├── models.py
│   ├── views.py
│   ├── utils.py
│   └── ...
│
├── BlockChainApp/
│   ├── settings.py
│   ├── urls.py
│   ├── wsgi.py
│   └── ...
│
├── contract/
│   ├── land-registry.sol
│   └── abi.json
│
├── static/
├── staticfiles/
├── manage.py
├── requirements.txt
├── .gitignore
├── README.md
└── ...
```

## Smart Contract

The main smart contract is located at:

```text
contract/land-registry.sol
```

The contract maintains property information including:

* Property ID
* Current owner
* Property address
* Previous owners

The main functions include:

```solidity
uploadproperty()
transfer()
propertydetail()
```

### `uploadproperty()`

Registers property information on the blockchain.

### `transfer()`

Transfers property ownership from the current owner to a new owner.

### `propertydetail()`

Returns the property's blockchain information, including the current owner and previous owners.

## Blockchain Configuration

The application is designed to communicate with a local Ganache blockchain.

Default development configuration:

```text
RPC URL: http://127.0.0.1:7545
Chain ID: 1337
```

The deployed contract address is configured in:

```text
app/utils.py
```

> The contract address can change when a new Ganache blockchain is created and the contract is redeployed.

## Prerequisites

Before running the project, install:

* Ubuntu/Linux
* Python 3.8+
* Node.js
* Ganache
* Git
* A Chromium-based browser
* MetaMask browser extension

## Installation

### 1. Clone the repository

```bash
git clone git@github.com:anismughal446/blockchain-land-registry.git
```

Enter the project directory:

```bash
cd blockchain-land-registry
```

### 2. Create a Python virtual environment

If Python 3.8 is available:

```bash
python3.8 -m venv venv38
```

Activate it:

```bash
source venv38/bin/activate
```

### 3. Install Python dependencies

```bash
pip install -r requirements.txt
```

## Environment Configuration

Create a `.env` file in the project root.

Example:

```env
GANACHE_URL=http://127.0.0.1:7545
```

Add any other required application secrets/configuration locally.

**Never commit `.env` to GitHub.**

The repository already ignores `.env` through `.gitignore`.

## Database Setup

Run Django migrations:

```bash
python manage.py migrate
```

Create an administrator account if required:

```bash
python manage.py createsuperuser
```

## Start Ganache

Start the local blockchain:

```bash
ganache --host 127.0.0.1 --port 7545 --chain.chainId 1337
```

Ganache provides:

* Local Ethereum accounts
* Test ETH
* JSON-RPC endpoint
* Local blockchain transactions

The application connects to:

```text
http://127.0.0.1:7545
```

## Deploying the Smart Contract

The Solidity contract is located at:

```text
contract/land-registry.sol
```

After starting Ganache, compile and deploy the contract using your preferred Solidity/Web3 deployment workflow.

After deployment, update the contract address in:

```text
app/utils.py
```

For example:

```python
CONTRACT_ADDRESS = "YOUR_DEPLOYED_CONTRACT_ADDRESS"
```

Also make sure the ABI used by the application corresponds to the deployed contract.

## Start Django

Run:

```bash
python manage.py runserver 127.0.0.1:8001
```

The application will be available at:

```text
http://127.0.0.1:8001/
```

## MetaMask

For browser-based blockchain functionality, configure MetaMask to connect to the local Ganache network.

Typical configuration:

```text
Network Name: Ganache Local
RPC URL: http://127.0.0.1:7545
Chain ID: 1337
Currency Symbol: ETH
```

Import/use a development wallet only.

**Never use a real mainnet wallet or real funds for local development.**

## Blockchain Transaction Flow

A typical property verification flow works approximately as follows:

```text
User
 │
 ▼
Django Web Interface
 │
 ▼
Django View
 │
 ▼
Web3.py
 │
 ▼
Ganache JSON-RPC
 │
 ▼
Solidity Smart Contract
 │
 ▼
Blockchain Transaction
 │
 ▼
Transaction Receipt
 │
 ▼
Django Application
 │
 ▼
Property Verification Status
```

## Data Storage

The project uses two different types of storage.

### Django Database

The local Django database stores application-level information such as:

* Users
* Land records
* Requests
* Offers
* Application workflow data
* Verification status
* Contract references

### Blockchain

The smart contract stores blockchain-related property information such as:

* Property ID
* Current owner
* Property address
* Previous owners

This separation allows the Django application to manage the user interface and application workflow while the blockchain provides an immutable transaction record.

## Git Workflow

This project uses Git for version control.

Before starting work:

```bash
git pull
```

Check changes:

```bash
git status
```

Review changes:

```bash
git diff
```

Stage changes:

```bash
git add .
```

Create a commit:

```bash
git commit -m "Describe the change"
```

Push to GitHub:

```bash
git push
```

## Recommended Commit Examples

```bash
git commit -m "Fix land verification transaction"
```

```bash
git commit -m "Update property transfer workflow"
```

```bash
git commit -m "Fix MetaMask integration"
```

```bash
git commit -m "Update smart contract ABI"
```

## Security

This repository intentionally excludes sensitive/local files through `.gitignore`.

The following files/directories should remain local:

```text
.env
db.sqlite3
*.sqlite3
venv/
venv38/
media/
```

### Never commit

Do not commit:

* Private keys
* Wallet seed phrases
* `.env` files containing secrets
* API keys
* Database credentials
* Production passwords
* Real cryptocurrency wallet credentials

The project uses a local development blockchain and should not be configured with real production credentials.

## Troubleshooting

### Ganache connection fails

Check whether Ganache is running:

```bash
ps aux | grep '[g]anache'
```

Test the RPC endpoint:

```bash
curl -X POST \
  -H "Content-Type: application/json" \
  --data '{"jsonrpc":"2.0","method":"eth_chainId","params":[],"id":1}' \
  http://127.0.0.1:7545
```

### Django system check

Run:

```bash
python manage.py check
```

### Check Django server

```bash
python manage.py runserver 127.0.0.1:8001
```

### Check Git status

```bash
git status
```

### Check Git remote

```bash
git remote -v
```

Expected:

```text
origin  git@github.com:anismughal446/blockchain-land-registry.git
```

## Development Notes

This project is primarily a **learning and development project** demonstrating blockchain integration with Django.

The local Ganache network is intended for development/testing rather than production use.

Before deploying a blockchain application to production, additional work would be required around:

* Smart contract security auditing
* Production blockchain infrastructure
* Wallet/key management
* Authentication and authorization
* Database security
* Transaction failure handling
* Input validation
* Access control
* Backup and disaster recovery
* Monitoring and logging

## Future Improvements

Potential future improvements include:

* Complete and test ownership transfer workflow
* Improved MetaMask transaction handling
* Better transaction status/error messages
* Smart contract event logging
* Blockchain transaction history
* Automated contract deployment
* Automated testing
* Unit tests for Django views and models
* Solidity smart contract tests
* Production database support
* Role-based access control
* Improved frontend UX
* Docker-based deployment
* CI/CD using GitHub Actions

## Author

**Anis Mughal**

GitHub:

```text
https://github.com/anismughal446
```

Repository:

```text
https://github.com/anismughal446/blockchain-land-registry
```

## License

This project is intended for educational and development purposes.

Add an appropriate open-source license if you decide to distribute the project publicly.
