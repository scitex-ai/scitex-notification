"""Shared helpers: an HTML element tree and an isolated local-link scheme."""

import os
from html.parser import HTMLParser

import pytest

_VOID = {"meta", "hr", "br", "img", "link", "input"}


class Node:
    """An element: ``tag``, ``attrs`` and ``children`` (Nodes and strings)."""

    def __init__(self, tag, attrs=None):
        self.tag = tag
        self.attrs = dict(attrs or {})
        self.children = []

    def find_all(self, tag):
        """Every descendant element named ``tag``, in document order."""
        found = []
        for child in self.children:
            if isinstance(child, Node):
                if child.tag == tag:
                    found.append(child)
                found += child.find_all(tag)
        return found

    def child_tags(self):
        return [c.tag for c in self.children if isinstance(c, Node)]

    def elements(self, tag):
        """Direct child elements named ``tag``."""
        return [c for c in self.children if isinstance(c, Node) and c.tag == tag]

    def own_text(self):
        """Text directly inside this element (not inside child elements)."""
        return "".join(c for c in self.children if isinstance(c, str))

    def text(self):
        """All text inside this element, entities decoded."""
        return "".join(c if isinstance(c, str) else c.text() for c in self.children)


class _Builder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#root")
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in _VOID:
            self.stack.append(node)

    def handle_endtag(self, tag):
        if tag in _VOID:
            return
        assert self.stack[-1].tag == tag, f"</{tag}> closes <{self.stack[-1].tag}>"
        self.stack.pop()

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def _parse(page):
    builder = _Builder()
    builder.feed(page)
    builder.close()
    assert len(builder.stack) == 1, f"unclosed <{builder.stack[-1].tag}>"
    return builder.root


@pytest.fixture
def parse_html():
    """``parse_html(page) -> Node``; fails on a mis-nested or unclosed tag."""
    return _parse



SCHEME_ENV = "SCITEX_NOTIFICATION_LOCAL_LINK_SCHEME"
_ENV_NAMES = ("SCITEX_DIR", "SCITEX_NOTIFICATION_CONFIG", SCHEME_ENV)


@pytest.fixture(autouse=True)
def link_scheme(tmp_path):
    """Run with no user/project config and no scheme variable (the default).

    Yields ``set_scheme(value)``: sets the variable, or removes it for ``None``.
    The user config root is ``tmp_path / "scitex" / "notification"``.
    """
    saved = {name: os.environ.get(name) for name in _ENV_NAMES}
    cwd = os.getcwd()
    for name in _ENV_NAMES:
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


# EOF
