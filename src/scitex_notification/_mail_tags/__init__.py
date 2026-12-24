#!/usr/bin/env python3
"""Tag mail in place: add or remove one keyword of ours on the mail of one folder.

Tags are IMAP keywords, the same thing Thunderbird stores for its tags. Nothing
is moved, copied, deleted or marked read; the guarded client refuses all of that
while tagging. A run is a dry run unless ``apply=True``.
"""

from ._tag import TagPlan, TagRefused, describe_tagging, tag_folder

__all__ = ["TagPlan", "TagRefused", "describe_tagging", "tag_folder"]

# EOF
