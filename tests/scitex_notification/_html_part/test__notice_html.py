"""Tests for the notice HTML part: nested lists under a DONE/RUNNING item."""

import re

from scitex_notification import render_message_html, render_template

META = {"agent": "worker-1", "host": "h"}


def _page(**sections):
    data = {"kind": "DONE", "title": "handler installed", "meta": META, **sections}
    subject, body = render_template("notice", data)
    return render_message_html("notice", subject, body)


def _flat(page):
    """The page with inline styles removed, for structural comparison."""
    return re.sub(r' style="[^"]*"', "", page)


def test_steps_become_an_ordered_list_inside_their_item():
    # Arrange
    done = [
        {
            "text": "ご確認の手順（ノートPCで）",
            "steps": ["メールを開く", "リンクを押す"],
        }
    ]
    # Act
    page = _flat(_page(done=done))
    # Assert
    assert (
        "<ul>\n<li>ご確認の手順（ノートPCで）"
        "<ol><li>メールを開く</li><li>リンクを押す</li></ol></li>\n</ul>"
    ) in page


def test_items_become_an_unordered_list_inside_their_item():
    # Arrange
    running = [{"text": "two jobs", "items": ["build", "upload"]}]
    # Act
    page = _flat(_page(running=running))
    # Assert
    assert "<li>two jobs<ul><li>build</li><li>upload</li></ul></li>" in page


def test_plain_items_stay_flat_list_items():
    # Arrange
    done = ["first", "second"]
    # Act
    page = _flat(_page(done=done))
    # Assert
    assert "<ul>\n<li>first</li>\n<li>second</li>\n</ul>" in page


def test_nested_lines_get_links_code_spans_and_escaping():
    # Arrange
    done = [
        {
            "text": "check <b>this</b>",
            "steps": [r"open C:\Users\x\Downloads\dir\ ", "run `make test` & wait"],
        }
    ]
    # Act
    page = _flat(_page(done=done))
    # Assert
    assert (
        "<li>check &lt;b&gt;this&lt;/b&gt;<ol>"
        '<li>open <a href="scitex-open:///C:/Users/x/Downloads/dir/">'
        "C:\\Users\\x\\Downloads\\dir\\</a></li>"
        "<li>run <code>make test</code> &amp; wait</li></ol></li>"
    ) in page


def test_reply_line_of_a_question_uses_the_code_style():
    # Arrange
    questions = [{"text": "Ship it?", "options": ["yes", "no"], "recommend": "A"}]
    data = {"kind": "NEEDS-YOU", "title": "ship", "meta": META, "questions": questions}
    subject, body = render_template("notice", data)
    # Act
    page = render_message_html("notice", subject, body)
    # Assert
    assert re.search(r'reply: <code style="[^"]*monospace[^"]*">1 A</code>', page)
