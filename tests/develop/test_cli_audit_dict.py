"""The owner CLI-audit dictionary ships in the package and matches the repo layer.

scitex-dev audit-cli reads `<pkg>/_cli_audit_dict.yaml` from the INSTALLED
package when `scitex notification` is mounted under the scitex umbrella. The
repo-tree `.scitex/dev/cli-audit-dict.yaml` alone never reached the wheel, so
the umbrella audit failed on `scitex notification email`.
"""

from importlib.resources import files
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]


def _vocabulary(text):
    """`{section: [word, ...]}` from the dictionary's flat key/list layout."""
    sections = {}
    current = None
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line:
            continue
        if not line.startswith(" ") and line.endswith(":"):
            current = sections.setdefault(line[:-1], [])
        elif line.lstrip().startswith("- ") and current is not None:
            current.append(line.lstrip()[2:].strip())
    return sections


def _packaged():
    resource = files("scitex_notification").joinpath("_cli_audit_dict.yaml")
    return _vocabulary(resource.read_text())


def test_packaged_dictionary_declares_email_as_a_noun():
    # Arrange
    vocabulary = _packaged()
    # Act
    nouns = vocabulary["nouns"]
    # Assert
    assert "email" in nouns


def test_packaged_dictionary_matches_the_repo_tree_layer():
    # Arrange
    repo_layer = _REPO / ".scitex/dev/cli-audit-dict.yaml"
    # Act
    expected = _vocabulary(repo_layer.read_text())
    # Assert
    assert _packaged() == expected
