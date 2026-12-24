"""`scitex-notification skills install` targets, fake HOME in tmp_path."""

from __future__ import annotations

import os

import pytest
from click.testing import CliRunner

from scitex_notification._cli._skills import _layout_installer, skills_group

HAS_LAYOUT = _layout_installer() is not None


@pytest.fixture
def home(tmp_path):
    home = tmp_path / "home"
    (home / ".claude" / "skills").mkdir(parents=True)
    saved = {key: os.environ.get(key) for key in ("HOME", "SCITEX_DIR")}
    os.environ["HOME"] = str(home)
    os.environ.pop("SCITEX_DIR", None)
    yield home
    for key, value in saved.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value


def test_explicit_dest_links_package_dir(tmp_path):
    # Arrange
    dest = tmp_path / "flat"
    # Act
    result = CliRunner().invoke(skills_group, ["install", "--dest", str(dest)])
    # Assert
    assert (result.exit_code, (dest / "scitex-notification").is_symlink()) == (0, True)


@pytest.mark.skipif(not HAS_LAYOUT, reason="scitex-dev predates the skills layout")
def test_default_install_uses_layout(home):
    # Arrange
    skill = home / ".scitex/skills/notification/public/scitex-notification/SKILL.md"
    # Act
    result = CliRunner().invoke(skills_group, ["install", "--no-link"])
    # Assert
    assert (result.exit_code, skill.is_file()) == (0, True)


@pytest.mark.skipif(not HAS_LAYOUT, reason="scitex-dev predates the skills layout")
def test_default_install_leaves_old_store_alone(home):
    # Arrange
    old = home / ".scitex" / "dev" / "skills" / "scitex-notification"
    # Act
    CliRunner().invoke(skills_group, ["install", "--no-link"])
    # Assert
    assert old.exists() is False


@pytest.mark.skipif(not HAS_LAYOUT, reason="scitex-dev predates the skills layout")
def test_default_install_links_agents_hub(home):
    # Arrange
    link = home / ".agents" / "skills" / "scitex-notification"
    # Act
    CliRunner().invoke(skills_group, ["install", "--no-link"])
    # Assert
    assert (
        link.resolve()
        == home / ".scitex/skills/notification/public/scitex-notification"
    )


@pytest.mark.skipif(HAS_LAYOUT, reason="fallback only runs on an older scitex-dev")
def test_default_install_falls_back_to_old_store(home):
    # Arrange
    old = home / ".scitex" / "dev" / "skills" / "scitex-notification"
    # Act
    result = CliRunner().invoke(skills_group, ["install"])
    # Assert
    assert (result.exit_code, old.is_symlink()) == (0, True)
