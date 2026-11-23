from django.db import models

from apps.signoffs.models import SignableForm


class DemoVoucher(SignableForm):
    usd_total = models.DecimalField(max_digits=10, decimal_places=2)
    flow = models.CharField(max_length=40, default="demovoucher")

    @property
    def FORM_TYPE(self):  # noqa: N802 - mirrors the class attribute real forms set
        return self.flow

    def canonical_content(self):
        return {"usd_total": self.usd_total}

    def signoff_summary(self):
        return f"Demo voucher #{self.pk} · USD {self.usd_total}"
