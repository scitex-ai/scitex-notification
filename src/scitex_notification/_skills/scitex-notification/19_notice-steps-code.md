---
description: |
  [TOPIC] Nested steps and code spans in notices
  [DETAILS] A DONE/RUNNING notice item may carry numbered steps or sub-bullets (one level): the data form {"text", "steps"|"items"}, the plain-text layout (four-space indent), the nested <ol>/<ul> in the HTML part, validation rules; and `backticks` rendered as monospace <code> in the HTML part.
tags: [scitex-notification-notice-steps-code]
---

# Nested steps and code spans in notices

Both features change how a notice reads; neither changes what a flat notice
looks like. Plain strings render exactly as before.

## Steps or sub-bullets under an item

A `done` / `running` item is a string, or a mapping with `text` and ONE of:

| Key | Renders as | Use for |
|---|---|---|
| `steps` | `1.` `2.` `3.` under the item | a procedure the reader follows in order |
| `items` | `-` sub-bullets under the item | parts of one result |

```python
stxn.render_template("notice", {
    "kind": "DONE",
    "title": "link handler installed",
    "done": [
        "handler installed on the laptop",
        {"text": "How to check (on the laptop)", "steps": [
            "open this mail in Thunderbird",
            r"click C:\Users\x\Downloads\report\ ",
            "if nothing opens, run `Get-Content handler.log`",
        ]},
    ],
    "meta": {"agent": "worker-1", "host": "h"},
})
```

Plain-text part (what `validate_message` checks and what a reply quotes):

```text
■ DONE
  - handler installed on the laptop
  - How to check (on the laptop)
    1. open this mail in Thunderbird
    2. click C:\Users\x\Downloads\report\
    3. if nothing opens, run `Get-Content handler.log`
```

HTML part: the steps are an `<ol>` (sub-bullets a `<ul>`) inside the item's
`<li>`, so mail clients indent and number them.

Rules:

- one nesting level; a step or sub-bullet is a single line, never a mapping;
- nested lines are indented four spaces: `    1. text` or `    - text`;
- steps are numbered 1, 2, 3 ... in order; an item has steps or sub-bullets,
  not both; no blank line inside an item;
- every nested line is a content line: it counts toward `NOTICE_MAX_LINES` (40)
  and is at most `NOTICE_MAX_LINE_CHARS` (200) characters including its indent;
- questions under NEEDS YOU keep their own layout (options, recommend, reply)
  and take no steps.

## Code spans: `` `...` ``

Text between two backticks on one line is a command or a literal value. The
HTML part shows it in a monospace `<code>` box (inline CSS: monospace font,
light grey background, thin border) without the backticks; the plain-text part
keeps the backticks as written.

| Written | HTML part |
|---|---|
| `` run `make test` first `` | run `<code>make test</code>` first |
| `` `a && b > c` `` | `<code>a &amp;&amp; b &gt; c</code>` (escaped, never markup) |
| `` `copy C:\in\a.csv U:\out\` `` | one code span; nothing inside is linked |
| `` `C:\Users\x\Downloads\dir\` `` | a code span that is also a link (see below) |

A code span is literal: URLs and paths inside it are not linked. The one
exception is a span holding exactly one bare path (no spaces), which is linked
like the same path written without backticks. To link a path with spaces use
`<C:\My Files\a b.pdf>`, not backticks.

A single backtick, or a pair with nothing between, stays ordinary text.
