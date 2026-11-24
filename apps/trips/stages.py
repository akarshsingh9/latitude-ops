from apps.signoffs import engine

from .models import Trip


def refresh_stage(trip):
    """Move the trip's stage to match which forms are signed. Stage 3 knows only the briefing."""
    briefing = getattr(trip, "briefing", None)
    done = briefing is not None and engine.next_step(briefing) is None
    stage = Trip.Stage.PETTY_CASH if done else Trip.Stage.BRIEFING
    if trip.stage != stage:
        trip.stage = stage
        trip.save(update_fields=["stage"])
