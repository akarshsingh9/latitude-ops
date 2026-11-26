"""Role names people see ("Ops Head", "Ops Manager") are not the codes saved in the database.

The codes stay `ops_manager` and `ops_officer`. Sign-offs can never be updated, so renaming the
codes would make an old sign-off read as the other role."""

import pytest
from django.urls import reverse

from apps.accounts.models import Role
from apps.signoffs.models import SignOff

pytestmark = pytest.mark.django_db


def test_names_shown_to_people_and_codes_kept():
    assert (Role.OPS_MANAGER.value, Role.OPS_MANAGER.label) == ("ops_manager", "Ops Head")
    assert (Role.OPS_OFFICER.value, Role.OPS_OFFICER.label) == ("ops_officer", "Ops Manager")
    assert Role.ADMIN.label == "Admin"


def test_a_user_shows_the_new_role_name(officer, manager):
    assert officer.get_role_display() == "Ops Manager"
    assert manager.get_role_display() == "Ops Head"
    assert officer.display_label.endswith("· Ops Manager")
    assert manager.display_label.endswith("· Ops Head")


def test_old_signoff_rows_show_the_new_names():
    # Rows saved before the rename hold the old codes; they must read as the same people.
    assert SignOff(role="ops_officer").role_label == "Ops Manager"
    assert SignOff(role="ops_manager").role_label == "Ops Head"
    assert SignOff(role="driver").role_label == "Driver"


def test_dashboard_header_and_settings_use_the_new_names(client, manager, make_user):
    client.force_login(manager)
    assert "· Ops Head" in client.get(reverse("dashboard:settings")).content.decode()
    client.force_login(make_user("boss", Role.ADMIN))
    page = client.get(reverse("dashboard:settings")).content.decode()
    assert "Ops Managers, Ops Heads, admins" in page
    assert "Ops officer" not in page and "Ops manager" not in page


def test_user_picker_on_the_tablet_lists_ops_managers(tablet_client, make_trip, officer):
    # Role names appear in the tablet's "Signing as" list and the flow's step labels
    from apps.signoffs.flows import FLOWS

    labels = {s.name: s.display for flow in FLOWS.values() for s in flow.steps}
    assert labels["authorised"] == "Ops Head"
    assert labels["officer"] == "Ops Manager"
