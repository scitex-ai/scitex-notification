---
description: |
  [TOPIC] Clickable links to local files and folders in notices
  [DETAILS] Which written forms the notice HTML part turns into file:// links (Windows drive paths, UNC paths, file:// URLs), where a bare path ends, the <...> form for paths with spaces, win_path_link(path), and mail-client caveats.
tags: [scitex-notification-notice-file-links]
---

# Clickable local file and folder links

When a notice points the reader at a file or folder on their machine, write the
path as that machine sees it. The HTML part (`render_message_html("notice", ...)`,
sent by `send-agent-update` and `send_with_profile(..., html_body=)`) turns it
into a link; the plain-text part is left exactly as written.

## What to write

| Written in the notice | `href` in the HTML part |
|---|---|
| `C:\Users\x\Downloads\dir\` | `file:///C:/Users/x/Downloads/dir/` |
| `U:/home/x/report.pdf` | `file:///U:/home/x/report.pdf` |
| `C:\Users\x\Downloads\報告書\` | `file:///C:/Users/x/Downloads/%E5%A0%B1%E5%91%8A%E6%9B%B8/` |
| `<C:\My Files\a b.pdf>` | `file:///C:/My%20Files/a%20b.pdf` |
| `\\nas01\share\dir\a.pdf` | `file://nas01/share/dir/a.pdf` |
| `file:///C:/Users/x/Downloads/dir/` | the same URL, percent-encoded where needed |

The link text is the path as written. A trailing separator (a folder) is kept.
Forward and back slashes both work; non-ASCII names are percent-encoded as UTF-8.

## Where a bare path ends

A path written without delimiters ends at the first of:

- whitespace (a full-width space too);
- `<` `>` `"` `'` `` ` `` `|` `*` `?`;
- a full-width bracket `（）「」『』【】〔〕［］｛｝〈〉《》`;
- `、` `。` `，` `．` `；` `：` `！` `？`.

Trailing `.` `,` `;` `:` `!` `?` and a closing `)` `]` `}` with no opening partner
inside the path stay outside the link, so `(see C:\out\a.pdf).` links only
`C:\out\a.pdf`, while `C:\out\a(1).pdf` is linked whole.

Japanese text directly after a path is taken as part of it: write
`C:\out\報告書\ です` (a space) or `「C:\out\報告書\」です`, not `C:\out\報告書\です`.

## Paths with spaces: `<...>`

Put the path between angle brackets, like the URL delimiters of RFC 3986
Appendix C. Everything up to `>` is the path:

```text
  - report: <C:\Users\x\My Files\budget 2026 (final).xlsx>
  - folder: <\\nas01\share\my dir\>
  - <file:///C:/My Files/>
```

Use it also for a name that contains a full-width bracket, `、` or `。`.

## What is never linked

Relative paths, POSIX paths (`/home/x/a.pdf`, `~/a.pdf`), forward-slash
`//server/share` outside `<...>`, and every scheme other than `http`, `https`
and `file` (`javascript:`, `data:`, `smb:` ...). The `href` of a local link is
`file://` followed only by `A-Z a-z 0-9 _ . ~ - / : %`; link text is HTML-escaped.

## Python

```python
import scitex_notification as stxn

stxn.win_path_link(r"C:\Users\x\My Files\報告.pdf")
# 'file:///C:/Users/x/My%20Files/%E5%A0%B1%E5%91%8A.pdf'
stxn.win_path_link(r"\\nas01\share\dir")      # 'file://nas01/share/dir'
stxn.win_path_link("/home/x/a.pdf")           # ValueError: not a Windows path
```

There is no WSL-to-Windows path mapping: write the Windows path.

## Validation

Unchanged. A path line is an ordinary item: one line, at most
`NOTICE_MAX_LINE_CHARS` (200) characters, no tab; `reply=True` threads accept
the same lines. A long path that does not fit goes in as its folder.

## Mail clients

Whether a click on a `file:` link opens Explorer is client-dependent; verify by
test in the reader's client. Mail clients may refuse `file:` links from message
content. For Thunderbird, Bugzilla bug 538122 ("File links doesn't works in
e-mails", status REOPENED, https://bugzilla.mozilla.org/show_bug.cgi?id=538122)
holds user reports of such links not opening, one with the console message
"Security Error: Content at mailbox:///... may not load or link to file:///...".
No Thunderbird documentation page describing a supported setting was confirmed.
If a click does nothing, copy the link location or the visible path into
Explorer's address bar. The plain-text part always carries the path as written.
