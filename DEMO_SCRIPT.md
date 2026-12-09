# Demo script: Land Registry (Rawalpindi demo)

## Before the demo (do 30 minutes earlier)

1. Branch: feature/fbr-tax-gui, `git status` clean.
2. Fresh data (optional): `python manage.py seed_demo_rawalpindi --reset`
   then `python manage.py seed_demo_rawalpindi --password YOURPASSWORD`.
   Reset also deletes demo_bank, so recreate it (Group "Bank Officer").
3. Run `python manage.py runserver`, hard refresh (Ctrl+Shift+R).
4. Optional: `NADRA_ENFORCE = True` in BlockChainApp/settings.py.
5. Open one browser window per login (use private windows).

## Logins (password = the one you chose)

- demo_citizen1, demo_citizen2, demo_citizen3: citizens
- demo_bank: bank officer (lands on /bank/mortgages/)
- superuser: government side, /government/tax-analytics/

## Say this honestly

- Valuation rates are DEMO placeholders, not official FBR/DC rates.
- NADRA, 1Link payment and fingerprint are simulated. No biometric data is stored.
- Inheritance calculator covers basic Hanafi cases only; others go to manual review.
- Real integration would go through PLRA/NADRA/FBR.

## Scenes (about 10 minutes)

### 1. Buyer checks a property (demo_citizen2)
- Marketplace: 20 verified plots, search "Saddar".
- Click "View title history" on DEMO-RWP-017 or 018: three owners in a timeline,
  badges for Verified / Clear / Mortgaged.

### 2. Tax and undervaluation (demo_citizen2, then superuser)
- Tax & Fees: offers 001 and 004 show a red "Undervalued vs FBR" badge, PSID,
  seller and buyer tax split.
- Click "Pay via 1Link (demo)" on one PSID: it turns Paid.
- Superuser: /government/tax-analytics/ shows totals, tax by locality,
  undervaluation alerts, paid/unpaid count.
- Note: pick plots 009 or later for a LIVE new offer (001-008 already have one).

### 3. Bank mortgage lock (demo_bank)
- Login goes straight to Bank Mortgage Desk.
- Lock DEMO-RWP-009 (bank, loan amount). Open its title page: "Mortgaged" badge.
- Release: an NOC number is issued and the lock clears.

### 4. NADRA check (needs an accepted offer)
- Seller opens Received Requests and accepts an offer first.
- Buyer and seller each: Identity Verification, record consent,
  "Simulate NADRA check (demo)", then "NADRA verified".

### 5. Inheritance calculator (any citizen)
- Estate 12000000, 1 wife, 1 son, 1 daughter:
  wife 1/8, son 7/12, daughter 7/24.
- Tick "two or more brothers/sisters": Manual review message, no guess.

### 6. Transfer blocks (only with a real registered land)
- Demo plots have no blockchain contract, so run this scene only with a land that
  has a contract_id, with Ganache and MetaMask up.
- Unpaid PSID, active mortgage, or missing NADRA check stops the transfer
  BEFORE MetaMask signing.
- If Ganache is not ready, skip this scene and say it is covered by tests.

## Close
- Tax, mortgage and identity guards sit in front of the chain transfer.
- Next: Patwari GPS verification, real PLRA/NADRA/FBR integration, official rates.
