from weft_mpesa.receipt_records import ProtectedRecord


class WeftActivationCheck(ProtectedRecord):
    """Immutable setup history. Owner and creation identify the actor and time."""
