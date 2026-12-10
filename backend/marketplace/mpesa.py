import base64
import logging
import re
from decimal import Decimal
from urllib.parse import urlparse

import requests
from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)


class MpesaError(Exception):
    pass


def normalize_phone_number(phone_number):
    value = re.sub(r"[\s-]", "", phone_number or "")
    match = re.fullmatch(r"(?:\+?254|0)([17]\d{8})", value)
    if not match:
        raise ValueError("Enter a Kenyan Safaricom number, e.g. 0712345678 or 254712345678.")
    return f"254{match.group(1)}"


def _required_setting(name):
    value = getattr(settings, name, "")
    if not value:
        raise MpesaError(f"{name} must be configured in backend/.env.")
    return value


def _api_base_url():
    environment = settings.MPESA_ENVIRONMENT
    if environment == "sandbox":
        return "https://sandbox.safaricom.co.ke"
    if environment == "production":
        return "https://api.safaricom.co.ke"
    raise MpesaError("MPESA_ENVIRONMENT must be 'sandbox' or 'production'.")


def _callback_url():
    callback_url = _required_setting("MPESA_CALLBACK_URL")
    parsed_url = urlparse(callback_url)
    if parsed_url.scheme != "https" or not parsed_url.netloc:
        raise MpesaError("MPESA_CALLBACK_URL must be a publicly reachable HTTPS URL.")
    return callback_url


def _access_token():
    key = _required_setting("MPESA_CONSUMER_KEY")
    secret = _required_setting("MPESA_CONSUMER_SECRET")
    try:
        response = requests.get(
            f"{_api_base_url()}/oauth/v1/generate",
            params={"grant_type": "client_credentials"},
            auth=(key, secret),
            timeout=15,
        )
        response.raise_for_status()
        token = response.json().get("access_token")
    except (requests.RequestException, ValueError) as exc:
        logger.warning("Daraja OAuth request failed: %s", exc.__class__.__name__)
        raise MpesaError("Could not authenticate with Daraja. Check the M-Pesa app credentials.") from exc
    if not token:
        raise MpesaError("Daraja did not return an access token.")
    return token


def initiate_stk_push(payment, phone_number, account_reference=None, transaction_desc=None):
    shortcode = _required_setting("MPESA_SHORTCODE")
    passkey = _required_setting("MPESA_PASSKEY")
    callback_url = _callback_url()
    amount = Decimal(payment.amount)
    if amount < 1:
        raise MpesaError("An M-Pesa payment must be at least KES 1.")

    timestamp = timezone.localtime().strftime("%Y%m%d%H%M%S")
    password = base64.b64encode(
        f"{shortcode}{passkey}{timestamp}".encode("utf-8")
    ).decode("ascii")
    payload = {
        "BusinessShortCode": shortcode,
        "Password": password,
        "Timestamp": timestamp,
        "TransactionType": settings.MPESA_TRANSACTION_TYPE,
        "Amount": int(amount),
        "PartyA": phone_number,
        "PartyB": shortcode,
        "PhoneNumber": phone_number,
        "CallBackURL": callback_url,
        "AccountReference": (account_reference or f"Order{payment.order_id}")[:12],
        "TransactionDesc": (transaction_desc or f"ShambaRoute order {payment.order_id}")[:13],
    }

    try:
        response = requests.post(
            f"{_api_base_url()}/mpesa/stkpush/v1/processrequest",
            json=payload,
            headers={"Authorization": f"Bearer {_access_token()}"},
            timeout=20,
        )
        response.raise_for_status()
        result = response.json()
    except (requests.RequestException, ValueError) as exc:
        logger.warning("Daraja STK request failed: %s", exc.__class__.__name__)
        raise MpesaError("Could not submit the M-Pesa payment request to Daraja.") from exc

    if result.get("ResponseCode") != "0":
        message = result.get("ResponseDescription") or result.get("errorMessage")
        logger.warning("Daraja rejected STK request with response code %s", result.get("ResponseCode"))
        raise MpesaError(message or "Daraja rejected the M-Pesa payment request.")
    if not result.get("CheckoutRequestID"):
        raise MpesaError("Daraja accepted the request without a checkout reference.")
    return result


def b2c_is_configured():
    required = (
        "MPESA_SHORTCODE",
        "MPESA_CONSUMER_KEY",
        "MPESA_CONSUMER_SECRET",
        "MPESA_B2C_INITIATOR_NAME",
        "MPESA_B2C_SECURITY_CREDENTIAL",
        "MPESA_B2C_RESULT_URL",
        "MPESA_B2C_TIMEOUT_URL",
    )
    if not all(getattr(settings, name, "") for name in required):
        return False
    result_url = urlparse(settings.MPESA_B2C_RESULT_URL)
    timeout_url = urlparse(settings.MPESA_B2C_TIMEOUT_URL)
    return all(url.scheme == "https" and url.netloc for url in (result_url, timeout_url))


def initiate_b2c_payout(transfer):
    payload = {
        "InitiatorName": _required_setting("MPESA_B2C_INITIATOR_NAME"),
        "SecurityCredential": _required_setting("MPESA_B2C_SECURITY_CREDENTIAL"),
        "CommandID": getattr(settings, "MPESA_B2C_COMMAND_ID", "BusinessPayment"),
        "Amount": int(transfer.amount),
        "PartyA": _required_setting("MPESA_SHORTCODE"),
        "PartyB": transfer.phone_number,
        "Remarks": f"ShambaRoute {transfer.beneficiary} settlement"[:100],
        "QueueTimeOutURL": _required_setting("MPESA_B2C_TIMEOUT_URL"),
        "ResultURL": _required_setting("MPESA_B2C_RESULT_URL"),
        "Occasion": f"Order{transfer.settlement.order_id}"[:100],
    }

    try:
        response = requests.post(
            f"{_api_base_url()}/mpesa/b2c/v3/paymentrequest",
            json=payload,
            headers={"Authorization": f"Bearer {_access_token()}"},
            timeout=20,
        )
        response.raise_for_status()
        result = response.json()
    except (requests.RequestException, ValueError) as exc:
        logger.warning("Daraja B2C request failed: %s", exc.__class__.__name__)
        raise MpesaError("Could not submit the M-Pesa settlement to Daraja.") from exc

    if result.get("ResponseCode") != "0":
        message = result.get("ResponseDescription") or result.get("errorMessage")
        logger.warning("Daraja rejected B2C request with response code %s", result.get("ResponseCode"))
        raise MpesaError(message or "Daraja rejected the M-Pesa settlement.")
    if not result.get("ConversationID") or not result.get("OriginatorConversationID"):
        raise MpesaError("Daraja accepted the settlement without conversation references.")
    return result
