from decimal import Decimal

from django.shortcuts import render

from apps.accounts.decorators import tablet_required
from apps.signoffs import engine

from .models import DemoVoucher


@tablet_required
def demo(request):
    """DEBUG-only page to try the PIN modal on the tablet; stage 4 replaces it."""
    voucher, _ = DemoVoucher.objects.get_or_create(pk=1, defaults={"usd_total": Decimal("1037.00")})
    return render(
        request,
        "signable/demo.html",
        {
            "voucher": voucher,
            "next_step": engine.next_step(voucher),
            "log": engine.signoff_log(voucher),
        },
    )
