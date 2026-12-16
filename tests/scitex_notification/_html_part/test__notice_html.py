"""Tests for the notice HTML part: nested lists and code, by parsed structure."""

from scitex_notification import render_message_html, render_template
from scitex_notification._templates import NOTICE_RULE

META = {"agent": "worker-1", "host": "compute-01", "refs": ["card-7"]}
SUBJECT = "[SciTeX][worker-1] DONE: key rotation"
FOOTER = f"\n{NOTICE_RULE}\nagent: worker-1 | host: compute-01 | card/PR: card-7\n"
INSTALL = "uv pip install --python ~/venv/bin/python 'scitex-notification>=1.0'"


def _page(parse_html, **sections):
    data = {"kind": "DONE", "title": "key rotation", "meta": META, **sections}
    subject, body = render_template("notice", data)
    return parse_html(render_message_html("notice", subject, body))


def _section_list(root, name):
    """The top-level list element that follows the ``<h3>`` named ``name``."""
    body = root.find_all("body")[0]
    children = [c for c in body.children if not isinstance(c, str)]
    index = next(
        i for i, c in enumerate(children) if c.tag == "h3" and c.text() == name
    )
    return children[index + 1]


def _headline(li):
    """The bold headline of a topic that has sub-items."""
    return li.elements("span")[0].text()


def test_ordered_sub_items_are_an_ol_inside_the_parent_li(parse_html):
    # Arrange
    item = {"text": "rotate the key:", "sub": ["export", "import"], "ordered": True}
    # Act
    done = _section_list(_page(parse_html, done=[item, "tail"]), "DONE")
    # Assert
    parent = done.elements("li")[0]
    assert (
        done.tag,
        len(done.elements("li")),
        _headline(parent),
        parent.child_tags(),
        [li.text() for li in parent.elements("ol")[0].elements("li")],
    ) == ("ul", 2, "rotate the key:", ["span", "ol"], ["export", "import"])


def test_unordered_sub_items_are_a_ul_inside_the_parent_li(parse_html):
    # Arrange
    item = {"text": "hosts", "sub": ["compute-01", "compute-02"]}
    # Act
    running = _section_list(
        _page(parse_html, running=[item]), "RUNNING (no action needed)"
    )
    # Assert
    parent = running.elements("li")[0]
    assert (
        parent.child_tags(),
        [li.text() for li in parent.elements("ul")[0].elements("li")],
    ) == (["span", "ul"], ["compute-01", "compute-02"])


def test_item_without_sub_items_has_no_nested_list(parse_html):
    # Arrange
    done = ["one", "two"]
    # Act
    section = _section_list(_page(parse_html, done=done), "DONE")
    # Assert
    assert [li.child_tags() for li in section.elements("li")] == [[], []]


def test_legacy_indented_string_items_render_nested(parse_html):
    # Arrange
    done = ["to install:", "  1) stop the service", "  2) upgrade", "after", "  note"]
    # Act
    section = _section_list(_page(parse_html, done=done), "DONE")
    # Assert
    first, second = section.elements("li")
    assert (
        _headline(first),
        [li.text() for li in first.elements("ol")[0].elements("li")],
        _headline(second),
        [li.text() for li in second.elements("ul")[0].elements("li")],
    ) == ("to install:", ["stop the service", "upgrade"], "after", ["note"])


def test_hand_written_nested_body_renders_nested(parse_html):
    # Arrange
    body = "■ DONE\n  - rotate:\n    1. export\n    2. import\n" + FOOTER
    # Act
    root = parse_html(render_message_html("notice", SUBJECT, body))
    # Assert
    parent = _section_list(root, "DONE").elements("li")[0]
    assert [li.text() for li in parent.elements("ol")[0].elements("li")] == [
        "export",
        "import",
    ]


def test_command_on_its_own_sub_line_is_a_pre_block(parse_html):
    # Arrange
    item = {"text": "install:", "sub": ["stop it", f"`{INSTALL}`"], "ordered": True}
    # Act
    section = _section_list(_page(parse_html, done=[item]), "DONE")
    # Assert
    steps = section.elements("li")[0].elements("ol")[0].elements("li")
    assert (steps[1].child_tags(), steps[1].text()) == (["pre"], INSTALL)


def test_inline_code_in_an_item_is_a_code_element(parse_html):
    # Arrange
    done = ["ran `make check` on develop"]
    # Act
    section = _section_list(_page(parse_html, done=done), "DONE")
    # Assert
    item = section.elements("li")[0]
    assert (
        [c.text() for c in item.elements("code")],
        item.text(),
    ) == (["make check"], "ran make check on develop")


def test_inline_code_in_a_question_and_its_options(parse_html):
    # Arrange
    data = {
        "kind": "NEEDS-YOU",
        "title": "upgrade?",
        "meta": META,
        "questions": [
            {
                "text": "Run `pip install -U x` now?",
                "options": ["yes, `now`", "later"],
                "recommend": "A",
            }
        ],
    }
    subject, body = render_template("notice", data)
    # Act
    root = parse_html(render_message_html("notice", subject, body))
    # Assert
    question = _section_list(root, "NEEDS YOU").elements("li")[0]
    assert [c.text() for c in question.find_all("code")][:2] == [
        "pip install -U x",
        "now",
    ]


def test_markup_in_items_and_sub_items_is_escaped(parse_html):
    # Arrange
    attack = "<img src=x onerror=alert(1)> `</code></li></ul><script>x()</script>`"
    item = {"text": attack, "sub": [attack, "`</pre><script>y()</script>`"]}
    # Act
    root = _page(parse_html, done=[item])
    # Assert
    section = _section_list(root, "DONE")
    assert (
        root.find_all("script") + root.find_all("img"),
        len(section.elements("li")),
        section.elements("li")[0].elements("span")[0].own_text().strip(),
    ) == ([], 1, "<img src=x onerror=alert(1)>")


def test_no_element_carries_an_event_handler_or_script_url(parse_html):
    # Arrange
    attack = '`x" onmouseover="alert(1)` <a href="javascript:alert(1)">y</a>'
    item = {"text": attack, "sub": [attack]}
    # Act
    root = _page(parse_html, done=[item])
    # Assert
    nodes = [n for tag in ("a", "code", "pre", "li", "ul") for n in root.find_all(tag)]
    assert not [
        (n.tag, key, value)
        for n in nodes
        for key, value in n.attrs.items()
        if key.startswith("on") or "javascript:" in (value or "")
    ]


def test_topic_with_sub_items_has_a_bold_headline(parse_html):
    # Arrange
    item = {"text": "release 14", "items": ["merged", "deployed to dev"]}
    # Act
    section = _section_list(_page(parse_html, done=[item, "flat"]), "DONE")
    # Assert
    topic, flat = section.elements("li")
    assert (
        "font-weight: bold" in topic.elements("span")[0].attrs["style"],
        flat.child_tags(),
    ) == (True, [])


def test_topics_are_spaced_and_sub_items_smaller(parse_html):
    # Arrange
    item = {"text": "release 14", "sub": ["merged"]}
    # Act
    section = _section_list(
        _page(parse_html, running=["a", item]), "RUNNING (no action needed)"
    )
    # Assert
    styles = [li.attrs.get("style", "") for li in section.elements("li")]
    sub_list = section.elements("li")[1].elements("ul")[0].attrs["style"]
    assert (
        all("margin: 0 0 0.9em" in style for style in styles),
        "font-size: 13px" in sub_list,
        "padding-left" in sub_list,
    ) == (True, True, True)


# EOF
