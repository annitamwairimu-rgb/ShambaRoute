# ShambaRoute Kenya MVP

Local Django REST API + React frontend for Kenyan farmers, manufacturers and artisans,
buyers, and transporters.

The marketplace supports fresh produce, textiles, footwear, furniture, crafts, home goods,
and processed foods. Listings use product-specific units and shipping weights. Buyers can
add products to a persistent cart, remove or update cart items, request samples, message verified
suppliers, match handling and transport, and track delivery. Cart checkout accepts a map pin or
an address with coordinates, then compares verified carriers by capacity, route estimate, rates,
storage services, and contact options. Orders include server-calculated delivery estimates.
Buyers can review pending payments and past orders from Browse → Order & payment history.
Handover codes appear to buyers only after the order is paid and seller-confirmed. A seller can
confirm an order only after Daraja confirms payment; confirmation creates the route-priced job.
Only verified transporters can browse and accept paid delivery jobs. After the buyer's handover
code is validated, the system records the farmer and transporter payout allocations.
Transporters also see paid return cargo within 25 km of their latest completed drop-off, subject
to the selected vehicle's capacity.
Seller browsing is available from the Browse menu. Route maps show pickup-to-destination
overviews; live vehicle GPS is not part of this MVP.
Sellers can browse opt-in buyers from Browse → Find buyers, start a ShambaRoute chat, or use
the buyer's shared phone and email links. Buyers control whether their contact profile is listed.
The ShambaRoute Advisor gives guided, data-backed marketplace and delivery answers in English
or Kiswahili. It is not a generative AI model and does not expose private contact details or delivery codes.

## Run

Backend:
```powershell
cd backend
.\\venv\\Scripts\\python.exe manage.py migrate
.\\venv\\Scripts\\python.exe manage.py seed
.\\venv\\Scripts\\python.exe manage.py runserver
```

Frontend:
```powershell
cd frontend
npm.cmd run dev
```

Open `http://localhost:5173`.

## M-Pesa STK Push (Daraja)

Configure these values in `backend/.env`; never commit that file:

```dotenv
MPESA_ENVIRONMENT=sandbox
MPESA_CONSUMER_KEY=
MPESA_CONSUMER_SECRET=
MPESA_SHORTCODE=
MPESA_PASSKEY=
MPESA_CALLBACK_URL=
MPESA_TRANSACTION_TYPE=CustomerPayBillOnline
```

Use the shortcode and passkey from the Daraja sandbox simulator. The callback must be
a publicly reachable HTTPS URL, for example
`https://<your-ngrok-host>/api/payments/callback/`. Start the Django API on port
8000, run `ngrok http 8000`, then set that HTTPS URL in `MPESA_CALLBACK_URL`. Add the
ngrok hostname to `ALLOWED_HOSTS` in `backend/.env` (comma-separated).

Run `python manage.py migrate` in `backend`. In the buyer dashboard add products to the cart,
review quantities, choose a delivery destination and transport service for each seller, and enter
the M-Pesa phone number. Checkout creates one order per product and sends one STK prompt per
seller shipment. Orders appear in each seller's incoming orders. Payment status updates to paid
only after Daraja's successful callback matches the requested amount and phone.
The current integration is configured for sandbox by default; switch to production only
after replacing credentials and shortcode with live Daraja values.

## M-Pesa settlement (Daraja B2C)

To send payouts after a delivery code is validated, configure an approved Daraja B2C product
and add these values to `backend/.env`:

```dotenv
MPESA_B2C_INITIATOR_NAME=
MPESA_B2C_SECURITY_CREDENTIAL=
MPESA_B2C_RESULT_URL=https://<your-public-host>/api/settlements/callback/
MPESA_B2C_TIMEOUT_URL=https://<your-public-host>/api/settlements/callback/
MPESA_B2C_COMMAND_ID=BusinessPayment
```

`MPESA_B2C_SECURITY_CREDENTIAL` must be the encrypted Daraja security credential, not an
M-Pesa PIN. The same consumer key, consumer secret, and shortcode are used for STK and B2C.
The payout is split without a platform fee: the farmer receives the product amount and the
transporter receives the quoted delivery fee. If B2C is not configured, both transfers remain
recorded as pending; after configuration, run
`python manage.py dispatch_pending_settlements` from `backend` to submit pending transfers.
Daraja callbacks update each transfer independently, so a partial payout is visible and is not
reported as fully settled. Failed or timed-out payouts require reconciliation before retrying.
Use only credentials and callback URLs issued for the corresponding Daraja environment.

## Demo accounts

The seed command creates demo accounts; log in with one instead of registering the same username again:

- `farmer1` through `farmer20`
- `maker1` through `maker7` (manufacturer / artisan)
- `buyer21` through `buyer26`
- `transporter27` through `transporter34`
- `SEL-001` through `SEL-006` (CSV demo sellers)
- `BUY-001` through `BUY-005` (opt-in demo buyers)
- `TRN-001` through `TRN-005` (CSV demo transporters and vehicles)

Password for all demo accounts: `Pass1234!`. New registrations need a username (and phone, if provided) that is not already in use.
Each CSV demo seller has a simulated sample listing shown in both the Marketplace and Sellers directory.
