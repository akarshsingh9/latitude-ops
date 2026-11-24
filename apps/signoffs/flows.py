"""Who signs each form, in what order, and how. Enforced by engine.sign()."""

from dataclasses import dataclass

from apps.accounts.models import Role

OPS_OFFICER = Role.OPS_OFFICER.value
OPS_MANAGER = Role.OPS_MANAGER.value
DRIVER = "driver"

PIN = "pin"
SIGNATURE = "signature"


@dataclass(frozen=True)
class Step:
    name: str
    role: str
    method: str
    label: str = ""
    # Step whose signer may not also sign this one (preparer can't approve their own voucher).
    not_same_signer_as: str = ""

    @property
    def display(self):
        return self.label or self.name


@dataclass(frozen=True)
class Flow:
    form_type: str
    steps: tuple
    model_label: str = ""  # "app_label.ModelName"; empty until that form's app exists

    def step(self, name):
        for step in self.steps:
            if step.name == name:
                return step
        raise KeyError(name)

    def index(self, name):
        return self.steps.index(self.step(name))


FLOWS = {}


def register_flow(form_type, steps, model_label=""):
    FLOWS[form_type] = Flow(form_type, tuple(steps), model_label)


def get_flow(form_type):
    return FLOWS[form_type]


# SPEC §6 and §5. The model_label is filled in when those apps get their models (stages 3 and 4).
register_flow(
    "pettycash",
    [
        Step("prepared", OPS_OFFICER, PIN, label="preparer"),
        Step("approved", OPS_MANAGER, PIN, label="approver", not_same_signer_as="prepared"),
        Step("paid_driver", DRIVER, SIGNATURE, label="driver"),
        Step("paid_officer", OPS_OFFICER, PIN, label="paying officer"),
    ],
    model_label="pettycash.Voucher",
)
register_flow(
    "briefing",
    [
        Step("officer", OPS_OFFICER, PIN, label="ops officer"),
        Step("driver", DRIVER, SIGNATURE, label="driver"),
    ],
    model_label="briefing.Briefing",
)
register_flow(
    "shortage",
    [
        Step("driver", DRIVER, SIGNATURE, label="driver"),
        Step("authorised", OPS_MANAGER, PIN, label="ops manager"),
    ],
    model_label="shortage.Shortage",
)
register_flow(
    "docsreturn",
    [
        Step("officer", OPS_OFFICER, PIN, label="ops officer"),
    ],
    model_label="docsreturn.DocsReturn",
)
