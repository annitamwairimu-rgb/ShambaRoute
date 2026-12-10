from django.core.management.base import BaseCommand

from marketplace.models import Settlement
from marketplace.settlements import dispatch_pending_settlement


class Command(BaseCommand):
    help = "Submit recorded pending order settlements to M-Pesa B2C when configured"

    def handle(self, *args, **options):
        settlements = Settlement.objects.filter(status__in=[
            Settlement.Status.PENDING,
            Settlement.Status.PARTIAL,
        ]).prefetch_related("transfers")
        count = 0
        for settlement in settlements:
            if settlement.transfers.filter(status="pending").exists():
                dispatch_pending_settlement(settlement)
                count += 1
        self.stdout.write(self.style.SUCCESS(f"Checked {count} settlements with pending transfers."))
