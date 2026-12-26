import pytest

from mcp_server.access import Actor, EmployeeRef, can_view, normalize_employee_id

E102 = EmployeeRef("E102", manager_id="E101")
E205 = EmployeeRef("E205", manager_id="E201")


@pytest.mark.parametrize(
    ("actor", "target", "allowed"),
    [
        (Actor("E102", "employee"), E102, True),
        (Actor("E102", "employee"), E205, False),
        (Actor("E101", "manager"), E102, True),
        (Actor("E101", "manager"), E205, False),
        (Actor("E001", "hr"), E102, True),
        (Actor("E001", "hr"), E205, True),
        # Being named as a manager is not enough without the manager role.
        (Actor("E101", "employee"), E102, False),
    ],
)
def test_can_view(actor, target, allowed):
    assert can_view(actor, target) is allowed


@pytest.mark.parametrize("raw", ["E102", "e102", "E 102", " e-102 "])
def test_common_ways_of_writing_an_id_are_accepted(raw):
    assert normalize_employee_id(raw) == "E102"


@pytest.mark.parametrize(
    "raw", ["", "102", "E1022", "E10", "E102; DROP TABLE employees", "E１０２"]
)
def test_other_ids_are_rejected(raw):
    with pytest.raises(ValueError, match="E followed by three digits"):
        normalize_employee_id(raw)
