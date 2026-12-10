import logging
from decimal import Decimal
from django.db import transaction

from .models import Settlement, SettlementTransfer
from .mpesa import MpesaError, b2c_is_configured, initiate_b2c_payout, normalize_phone_number

logger = logging.getLogger(__name__)


def create_order_settlement(order, transporter):
    settlement, _ = Settlement.objects.get_or_create(
        order=order,
        defaults={
            "farmer_amount": int(order.total_price),
            "transporter_amount": int(order.delivery_fee),
        },
    )
    payees = (
        (SettlementTransfer.Beneficiary.FARMER, order.produce.farmer, settlement.farmer_amount),
        (SettlementTransfer.Beneficiary.TRANSPORTER, transporter, settlement.transporter_amount),
    )
    for beneficiary, user, amount in payees:
        try:
            phone_number = normalize_phone_number(user.phone or "")
        except ValueError:
            phone_number = ""
        SettlementTransfer.objects.get_or_create(
            settlement=settlement,
            beneficiary=beneficiary,
            defaults={
                "amount": amount,
                "phone_number": phone_number,
                "result_description": "" if phone_number else "Add a valid Kenyan payout phone number.",
            },
        )
    return settlement


def refresh_settlement_status(settlement):
    statuses = list(settlement.transfers.values_list("status", flat=True))
    if statuses and all(status == SettlementTransfer.Status.PAID for status in statuses):
        settlement.status = Settlement.Status.PAID
    elif SettlementTransfer.Status.PAID in statuses:
        settlement.status = Settlement.Status.PARTIAL
    elif SettlementTransfer.Status.INITIATED in statuses:
        settlement.status = Settlement.Status.PROCESSING
    elif SettlementTransfer.Status.FAILED in statuses:
        settlement.status = Settlement.Status.FAILED
    else:
        settlement.status = Settlement.Status.PENDING
    settlement.save(update_fields=["status", "updated_at"])
    return settlement


def dispatch_pending_settlement(settlement):
    if not b2c_is_configured():
        logger.info("Settlement %s is pending because M-Pesa B2C is not configured.", settlement.id)
        settlement.transfers.filter(status=SettlementTransfer.Status.PENDING).update(
            result_description="Pending M-Pesa disbursement configuration."
        )
        return refresh_settlement_status(settlement)

    transfers = settlement.transfers.filter(status=SettlementTransfer.Status.PENDING).order_by("beneficiary")
    for transfer in transfers:
        if not transfer.phone_number:
            continue
        try:
            result = initiate_b2c_payout(transfer)
        except MpesaError as exc:
            logger.warning("Settlement transfer %s could not be initiated: %s", transfer.id, exc)
            transfer.status = SettlementTransfer.Status.FAILED
            transfer.result_description = str(exc)[:300]
            transfer.save(update_fields=["status", "result_description", "updated_at"])
            continue

        transfer.status = SettlementTransfer.Status.INITIATED
        transfer.conversation_id = result["ConversationID"]
        transfer.originator_conversation_id = result["OriginatorConversationID"]
        transfer.result_description = result.get("ResponseDescription", "M-Pesa payout submitted.")[:300]
        transfer.save(update_fields=[
            "status", "conversation_id", "originator_conversation_id", "result_description", "updated_at",
        ])
    return refresh_settlement_status(settlement)


def record_settlement_result(callback_result):
    conversation_id = callback_result.get("ConversationID")
    originator_conversation_id = callback_result.get("OriginatorConversationID")
    if not conversation_id and not originator_conversation_id:
        raise ValueError("Settlement callback is missing its conversation reference.")

    with transaction.atomic():
        transfers = SettlementTransfer.objects.select_for_update().filter(
            status=SettlementTransfer.Status.INITIATED,
        )
        transfer = transfers.filter(conversation_id=conversation_id).first() if conversation_id else None
        if transfer is None and originator_conversation_id:
            transfer = transfers.filter(originator_conversation_id=originator_conversation_id).first()
        if transfer is None:
            return None

        result_code = int(callback_result["ResultCode"])
        transfer.result_description = str(callback_result.get("ResultDesc", ""))[:300]
        if result_code == 0:
            parameters = callback_result.get("ResultParameters", {}).get("ResultParameter", [])
            metadata = {
                item.get("Key"): item.get("Value")
                for item in parameters
                if isinstance(item, dict)
            }
            if (
                metadata.get("TransactionAmount") is not None
                and Decimal(str(metadata["TransactionAmount"])) != Decimal(transfer.amount)
            ):
                raise ValueError("Settlement callback amount did not match the recorded transfer.")
            transfer.status = SettlementTransfer.Status.PAID
            transfer.transaction_id = str(callback_result.get("TransactionID", ""))[:32]
        else:
            transfer.status = SettlementTransfer.Status.FAILED
        transfer.save(update_fields=[
            "status", "transaction_id", "result_description", "updated_at",
        ])
        refresh_settlement_status(transfer.settlement)
        return transfer
