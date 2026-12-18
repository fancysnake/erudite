"""What a service did inside its transaction, read from the mocks it was given."""


def inside_transaction(parent):
    """Return the names of the calls made while `parent.transaction` was open."""
    names = [name for name, _, _ in parent.mock_calls]
    opened = names.index("transaction.atomic().__enter__")
    return names[opened + 1 : names.index("transaction.atomic().__exit__")]
