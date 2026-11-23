import re

import pytest
from django.contrib.auth import get_user_model

from apps.accounts import devices
from apps.accounts.models import Tablet

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin_client(client):
    client.force_login(get_user_model().objects.create_superuser("root", password="x"))
    return client


def test_adding_a_tablet_shows_a_code_that_enrols_it(admin_client, client):
    response = admin_client.post(
        "/admin/accounts/tablet/add/", {"code": "TAB-09", "label": "Ops desk tablet"}, follow=True
    )
    banner = " ".join(str(m) for m in response.context["messages"])
    code = re.search(r"TAB-09: ([A-Z0-9]{8})", banner).group(1)
    assert devices.enrol(code) is not None


def test_issue_new_code_action_replaces_the_old_code(admin_client):
    tablet, old = devices.create_tablet("TAB-10")
    response = admin_client.post(
        "/admin/accounts/tablet/",
        {"action": "new_enrolment_code", "_selected_action": [tablet.pk]},
        follow=True,
    )
    banner = " ".join(str(m) for m in response.context["messages"])
    new = re.search(r"TAB-10: ([A-Z0-9]{8})", banner).group(1)
    assert new != old
    assert devices.enrol(old) is None
    assert devices.enrol(new) is not None


def test_change_page_explains_the_code_state(admin_client):
    tablet, _ = devices.create_tablet("TAB-11")
    html = admin_client.get(f"/admin/accounts/tablet/{tablet.pk}/change/").content.decode()
    assert "shown only once" in html
    Tablet.objects.filter(pk=tablet.pk).update(enrolment_code_hash="")
    html = admin_client.get(f"/admin/accounts/tablet/{tablet.pk}/change/").content.decode()
    assert "Issue a new enrolment code" in html
