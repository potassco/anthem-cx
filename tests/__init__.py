"""Test suite for anthem-cx."""

from collections.abc import Sequence

from clingo.control import Control


def recording_control(messages: list[str]) -> type[Control]:
    """
    Get a clingo Control class that records the messages reported by clingo in messages.

    It can be patched in for Control to check which messages (warnings, errors) clingo reports.
    """

    class RecordingControl(Control):
        """A clingo Control recording messages instead of printing them."""

        def __init__(self, arguments: Sequence[str] = ()) -> None:
            super().__init__(list(arguments), logger=lambda _code, message: messages.append(message))

    return RecordingControl
