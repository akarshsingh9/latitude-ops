from django.apps import AppConfig


class SignableConfig(AppConfig):
    """Stand-in signable form so the sign-off engine can be tested and demoed before stage 4."""

    name = "tests.signable"
    label = "signable"

    def ready(self):
        from apps.signoffs.flows import (
            OPS_MANAGER,
            PIN,
            Step,
            get_flow,
            register_flow,
        )

        petty_cash_steps = get_flow("pettycash").steps
        register_flow("demovoucher", petty_cash_steps, "signable.DemoVoucher")
        # A manager can prepare here, so the preparer-can't-approve rule is the only guard.
        register_flow(
            "demo_manager_prepares",
            [
                Step("prepared", OPS_MANAGER, PIN, label="preparer"),
                Step("approved", OPS_MANAGER, PIN, label="approver", not_same_signer_as="prepared"),
            ],
            "signable.DemoVoucher",
        )
