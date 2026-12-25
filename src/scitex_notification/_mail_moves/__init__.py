#!/usr/bin/env python3
"""Move mails that a plan names one by one from one folder into another, checked."""

from ._move import MovePlan, MoveRefused, describe_move, move_mails

__all__ = ["MovePlan", "MoveRefused", "describe_move", "move_mails"]

# EOF
