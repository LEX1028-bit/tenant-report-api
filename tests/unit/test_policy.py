import pytest

from tenant_reports.policy import (
    ALL_FIELDS,
    SENSITIVE_FIELDS,
    can_manage_users,
    visible_fields,
)


@pytest.mark.parametrize("role", ["admin", "manager"])
def test_privileged_roles_see_everything(role):
    assert visible_fields([role]) == ALL_FIELDS


def test_analyst_never_sees_sensitive_fields():
    fields = set(visible_fields(["analyst"]))
    assert fields and not fields & SENSITIVE_FIELDS


def test_multiple_roles_get_the_union():
    assert visible_fields(["analyst", "manager"]) == ALL_FIELDS


def test_unknown_role_sees_nothing():
    assert visible_fields(["superuser"]) == ()


def test_column_order_is_stable():
    fields = visible_fields(["analyst"])
    assert list(fields) == [f for f in ALL_FIELDS if f in fields]


@pytest.mark.parametrize(
    ("roles", "expected"),
    [(["admin"], True), (["manager"], False), (["analyst"], False), (["analyst", "admin"], True)],
)
def test_only_admin_manages_users(roles, expected):
    assert can_manage_users(roles) is expected
