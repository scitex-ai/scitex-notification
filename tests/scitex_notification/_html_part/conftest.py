"""Fixtures for the HTML-part tests: an isolated local-link-scheme setting."""

import os

import pytest

SCHEME_ENV = "SCITEX_NOTIFICATION_LOCAL_LINK_SCHEME"
_NAMES = ("SCITEX_DIR", "SCITEX_NOTIFICATION_CONFIG", SCHEME_ENV)


@pytest.fixture(autouse=True)
def link_scheme(tmp_path):
    """Run with no user/project config and no scheme variable.

    Yields ``set_scheme(value)``: sets the variable, or removes it for ``None``.
    The user config root is ``tmp_path / "scitex" / "notification"``.
    """
    saved = {name: os.environ.get(name) for name in _NAMES}
    cwd = os.getcwd()
    for name in _NAMES:
        os.environ.pop(name, None)
    os.environ["SCITEX_DIR"] = str(tmp_path / "scitex")
    os.chdir(tmp_path)

    def set_scheme(value):
        if value is None:
            os.environ.pop(SCHEME_ENV, None)
        else:
            os.environ[SCHEME_ENV] = value

    yield set_scheme
    os.chdir(cwd)
    for name, value in saved.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value
