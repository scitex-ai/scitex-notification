---
description: |
  [TOPIC] Sub-items and inline code in notices
  [DETAILS] One level of sub-items under a DONE/RUNNING item ({text, sub, ordered} or four-space indented lines), how they count toward the 40-line limit, the two-space string convention, and backtick spans rendered as <code>/<pre> in the HTML part.
tags: [scitex-notification-notice-sub-items]
---

# Sub-items and inline code in a notice

Needs `scitex-notification>=0.9.3`. An older version renders a mapping item as
its Python text, so check the installed version before using the mapping form.

## Sub-items

A DONE or RUNNING item may carry one level of sub-items: a plain list, or
numbered steps.

Structured data (`render_template("notice", data)`, `--notice-file`,
`build_agent_notice`, the MCP tool):

```json
{"kind": "DONE", "title": "runtime upgrade ready",
 "done": [
   "tests green https://example.org/pr/12",
   {"text": "to install:", "ordered": true,
    "sub": ["stop the service",
            "`uv pip install --python ~/venv/bin/python 'pkg>=1.2'`",
            "start the service"]},
   {"text": "hosts checked", "sub": ["compute-01", "compute-02"]}],
 "meta": {"agent": "worker-1", "host": "compute-01", "refs": ["#12"]}}
```

| Key | Value |
|---|---|
| `text` | the item, one line (required) |
| `sub` | list of one-line strings; no mappings (one level only) |
| `ordered` | `true` for numbered steps; default `false` |

Plain text (what the renderer writes and the validator accepts):

```text
■ DONE
  - tests green https://example.org/pr/12
  - to install:
    1. stop the service
    2. `uv pip install --python ~/venv/bin/python 'pkg>=1.2'`
    3. start the service
  - hosts checked
    - compute-01
    - compute-02
```

Rules for hand-written text:

- A sub-item is exactly four spaces, then `- ` or `N. `, then the text.
- It follows an item (`  - `) or another sub-item of the same item.
- One form per item: all `- `, or all numbered from `1.` upward without gaps.
- No blank line inside a section; no deeper indent.

HTML part, laid out for a phone: items are spaced apart; an item with
sub-items shows its text as a bold headline, and its sub-items are a `<ul>` (or
`<ol>` when ordered) inside the parent `<li>`, indented, smaller and under a
thin left rule. Write one short headline per topic, details as sub-items.

## Line limits

| What | Counts as |
|---|---|
| an item | 1 content line |
| each sub-item | 1 content line |
| limit | `NOTICE_MAX_LINES` = 40 content lines per notice |
| each line, with its indent | at most `NOTICE_MAX_LINE_CHARS` = 200 characters |

An item with five steps is six content lines.

## String items starting with two spaces

Before nested items existed, callers wrote a sub-line as a string item with
two leading spaces; it rendered as a flat bullet. Such data still works and now
renders nested:

```json
{"done": ["to install:", "  1) stop the service", "  2) upgrade", "  3) start it"]}
```

- The indented string becomes a sub-item of the item before it.
- When every indented line of one item is numbered `1)` or `1.` in sequence,
  the list is ordered and the numbers are rewritten as `1.`, `2.`, ....
- Otherwise the list is unordered and a leading `-`, `*` or `•` is dropped.
- An indented first item (nothing before it) stays an ordinary item.

Prefer the mapping form in new code.

## Inline code

Wrap a command, file name or identifier in backticks: `` `make check` ``.

| Written | Plain-text part | HTML part |
|---|---|---|
| `` run `make check` `` | unchanged, backticks kept | `run <code>make check</code>` |
| span of at most 32 characters | unchanged | `<code>`, never wraps |
| longer span | unchanged | `<code>`, may wrap anywhere |
| a sub-item that is only one span | unchanged | a `<pre>` block |

- `<code>` and `<pre>` are monospace with a light background.
- A span is on one line and holds at least one character; a lone backtick is
  ordinary text. There is no escape for a backtick inside a span.
- Backticks work in questions, options, items and sub-items.
- Text inside a span is HTML-escaped like all other text, and URLs and local
  paths inside it still become links ([18_notice-file-links](18_notice-file-links.md)).
- A credential-shaped string is refused in code as anywhere else in a notice.
