import pytest
from django.contrib.auth import get_user_model

from apps.accounts.models import Role

pytestmark = pytest.mark.django_db


def test_admin_role_opens_the_django_admin(make_user, client):
    admin_user = make_user("boss", Role.ADMIN)
    assert admin_user.is_admin and admin_user.is_staff and admin_user.is_superuser
    client.force_login(admin_user)
    assert client.get("/admin/accounts/user/").status_code == 200


def test_other_roles_cannot_open_the_django_admin(make_user, client):
    for username, role in (("op", Role.OPS_OFFICER), ("mgr", Role.OPS_MANAGER), ("none", "")):
        user = make_user(username, role, pin=None, specimen=False)
        assert not user.is_admin and not user.is_staff
        client.force_login(user)
        assert client.get("/admin/accounts/user/").status_code == 302


def test_moving_off_the_admin_role_removes_access(make_user):
    user = make_user("boss", Role.ADMIN)
    user.role = Role.OPS_MANAGER
    user.save()
    user.refresh_from_db()
    assert not user.is_staff and not user.is_superuser


def test_a_plain_superuser_keeps_access_when_saved(db):
    root = get_user_model().objects.create_superuser("root", password="x")
    root.first_name = "Root"
    root.save()
    root.refresh_from_db()
    assert root.is_admin and root.is_staff and root.is_superuser
