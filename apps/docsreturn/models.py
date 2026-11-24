from django.db import models

from apps.signoffs import engine
from apps.signoffs.models import SignableForm


class DocsReturn(SignableForm):
    """Documents returned (SPEC.md section 10). One per trip; the officer sign-off closes the trip.

    `items` is a snapshot of the trip type document list when the form was opened. Each item:
    {"doc": id, "name": str, "received": bool}. A tick means received. Nothing is mandatory.
    """

    FORM_TYPE = "docsreturn"

    trip = models.OneToOneField("trips.Trip", on_delete=models.CASCADE, related_name="docsreturn")
    items = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Documents returned {self.trip}"

    @classmethod
    def start(cls, trip):
        items = [
            {"doc": td.document_id, "name": td.document.name, "received": False}
            for td in trip.trip_type.type_documents.select_related("document")
        ]
        return cls.objects.create(trip=trip, items=items)

    def received_count(self):
        """(received, total) for the "9 of 18 received" badge."""
        return sum(1 for i in self.items if i["received"]), len(self.items)

    def set_received(self, doc_id, received):
        for item in self.items:
            if item["doc"] == doc_id:
                item["received"] = bool(received)
                return True
        return False

    # --- state ---------------------------------------------------------------------------------

    @property
    def is_signed(self):
        return engine.next_step(self) is None

    @property
    def is_locked(self):
        return self.is_signed

    def canonical_content(self):
        trip = self.trip
        return {
            "manifest": trip.manifest_no,
            "trip_type": trip.trip_type.code,
            "items": [
                {"doc": i["doc"], "name": i["name"], "received": i["received"]} for i in self.items
            ],
        }

    def signoff_summary(self):
        trip = self.trip
        return f"Documents returned · {trip.truck.fleet_no} · {trip.manifest_no}"

    def signing_blocked(self, step_name):
        """The trip can close with any documents missing; only an open shortage holds it."""
        shortage = getattr(self.trip, "shortage", None)
        if step_name == "officer" and shortage is not None and shortage.is_open:
            return "The declaration of shortage still needs the ops manager."
        return ""

    def after_signoff(self, signoff):
        from apps.trips.stages import refresh_stage

        refresh_stage(self.trip)
