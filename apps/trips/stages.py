from apps.signoffs import engine

from .models import Trip

# Which voucher step is next -> the trip's stage.
VOUCHER_STAGES = {
    "prepared": Trip.Stage.PETTY_CASH,
    "approved": Trip.Stage.APPROVAL,
    "paid_driver": Trip.Stage.PAY_OUT,
    "paid_officer": Trip.Stage.PAY_OUT,
}


def refresh_stage(trip):
    """Move the trip's stage to match which forms are signed (briefing, petty cash, then return)."""
    from apps.docsreturn.models import DocsReturn
    from apps.pettycash.models import Voucher

    briefing = getattr(trip, "briefing", None)
    if briefing is None or engine.next_step(briefing) is not None:
        stage = Trip.Stage.BRIEFING
    else:
        voucher = Voucher.objects.filter(trip=trip).first()
        step = engine.next_step(voucher) if voucher else None
        if voucher is None:
            stage = Trip.Stage.PETTY_CASH
        else:
            stage = VOUCHER_STAGES[step.name] if step else Trip.Stage.ON_TRIP
            if stage == Trip.Stage.ON_TRIP:
                docs = DocsReturn.objects.filter(trip=trip).first()
                if docs is not None and engine.next_step(docs) is None:
                    stage = Trip.Stage.CLOSED
    if trip.stage != stage:
        trip.stage = stage
        trip.save(update_fields=["stage"])
