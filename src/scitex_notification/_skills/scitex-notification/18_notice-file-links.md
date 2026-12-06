---
description: |
  [TOPIC] Clickable links to local files and folders in notices
  [DETAILS] Which written forms the notice HTML part turns into links (Windows drive paths -> scitex-open:, UNC paths and file:// URLs -> file:), the scheme switch, the path_map knob for POSIX paths, what a scitex-open handler must do, where a bare path ends, the <...> form for paths with spaces, win_path_link(path, scheme), and mail-client caveats.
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
| `C:\Users\x\Downloads\dir\` | `scitex-open:///C:/Users/x/Downloads/dir/` |
| `U:/home/x/report.pdf` | `scitex-open:///U:/home/x/report.pdf` |
| `C:\out\報告.pdf` | `scitex-open:///b64/Qzovb3V0L-WgseWRii5wZGY` |
| `<C:\My Files\a b.pdf>` | `scitex-open:///b64/QzovTXkgRmlsZXMvYSBiLnBkZg` |
| `\\nas01\share\dir\a.pdf` | `file://nas01/share/dir/a.pdf` |
| `file:///C:/Users/x/Downloads/dir/` | the same `file:` URL, percent-encoded where needed |

The link text is the path as written, so it can still be copied. A trailing
separator (a folder) is kept. Forward and back slashes both work. What you
write does not change with the link form: always the plain Windows path.

### The two `scitex-open` forms

| Path | `href` |
|---|---|
| only `A-Z a-z 0-9 _ . ~ -` between separators | `scitex-open:///C:/dir/a.pdf` (readable) |
| anything else: a space, a non-ASCII character, `% & , ( ) # ' ...` | `scitex-open:///b64/<payload>` |

`<payload>` is the path with forward slashes (`C:/My Files/a b.pdf`), encoded
as UTF-8, then base64url (RFC 4648 section 5) without `=` padding.

Why not percent-encoding: a mail client decodes it before it starts the
handler. Thunderbird 153 turned `%E3%82%B7` back into `シ` and handed Windows
the raw character (measured 2026-12-05), so what the handler received was no
longer what the sender wrote, and a literal `%41` in a file name could not be
told from an escaped `A`. A `b64` link contains nothing a client can decode:
the handler gets the sender's bytes exactly. A path that needs no escape keeps
the readable form, which no client alters either. `file:` links still use
percent-encoding (0.9.4 wrote `scitex-open:///C:/My%20Files/...`; handlers
keep reading that form).

## Link scheme: `scitex-open` or `file`

Mail clients refuse to follow `file:` links from a message (Thunderbird: bug
538122). A drive-letter path is therefore linked as `scitex-open:///C:/...`,
which the reader's machine hands to a small registered handler. Without a
handler the link does nothing; the visible path still works by copy and paste.

| Setting | Value | Drive-letter path becomes |
|---|---|---|
| (default) | `scitex-open` | `scitex-open:///C:/...` |
| `SCITEX_NOTIFICATION_LOCAL_LINK_SCHEME=file` | `file` | `file:///C:/...` |
| `notification: {html: {local_link_scheme: file}}` in `config.yaml` | `file` | `file:///C:/...` |

The environment variable wins over `config.yaml` (user, project,
`SCITEX_NOTIFICATION_CONFIG`). Any other value raises `ValueError`. UNC paths
and `file://` URLs written by the author are always `file:` links.

### What a `scitex-open` handler must do

The package ships no handler. One is registered per user on the reader's
Windows machine (`HKCU\Software\Classes\scitex-open`, value `URL Protocol`,
`shell\open\command` ending in `"%1"`). Anyone who can put a link in front of
the reader can start it, so it must be harmless whatever the URL says:

- accept `scitex-open:` + up to three `/` + one of three spellings of a
  drive-letter path, and nothing else (no query, no fragment, no options,
  exactly one argument): `b64/<payload>` (strict: URL-safe alphabet, no
  padding, canonical, valid UTF-8; the result is the path and is not decoded
  again); a percent-encoded path; the same path after a client decoded it
  (raw non-ASCII characters);
- run every check below on the decoded path, whichever spelling carried it;
- refuse UNC and device paths, `.`/`..` segments, `:` after the drive, control
  and wildcard characters, trailing dots or spaces, over-long input;
- resolve links, junctions and drive mappings, then require the result to lie
  inside a configured list of folders;
- open a folder in Explorer; for a file open its folder with the file selected
  (`explorer.exe /select,"<path>"`). Never open or run the file itself.

## POSIX paths of the sending host: `path_map`

An agent on a Linux host can write the path as it sees it, when the knob
`notification.html.path_map` covers its prefix:

```yaml
notification:
  html:
    path_map:
      - {from: /home/x, to: 'U:\home\x'}
      - {from: /data/share, to: '\\nas01\share', hosts: [compute-*]}
```

| Written in the notice | `href` |
|---|---|
| `/home/x/proj/a.pdf` | `scitex-open:///U:/home/x/proj/a.pdf` |
| `~/proj/mail/` (home is `/home/x`) | `scitex-open:///U:/home/x/proj/mail/` |
| `/home/x/報告.pdf`, `</home/x/a b.pdf>` | `scitex-open:///b64/...` |
| `/etc/hosts`, `/home/other/a` | not linked (no prefix covers it) |

- Link text and the plain-text part keep the path as written.
- The longest `from` wins; `.` and `..` are resolved first. `hosts` (globs on
  the sending host's name) limits an entry to those hosts.
- `from`: absolute POSIX path; `to`: Windows path. `local_path_map()` raises
  `ValueError` otherwise; rendering skips such an entry.
- Files, low to high: `notice-filing.yaml`, `config.yaml` (user root), project
  `config.yaml`, `SCITEX_NOTIFICATION_CONFIG`; a later `path_map` replaces an
  earlier one whole.

http(s) URLs end like bare paths, except that `? * |` belong to them. Not
linked: a URL with `user:password@` or a credential-like query parameter
(`token`, `api_key`, `signature`, ...).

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

Relative paths, POSIX paths no `path_map` prefix covers, forward-slash
`//server/share` outside `<...>`, and every scheme other than `http`, `https`
and `file` (`javascript:`, `data:`, `smb:` ...); a `scitex-open:` URL typed in
the text is not linked either, only a path is. The `href` of a local link is
`file://` or `scitex-open:///` followed only by `A-Z a-z 0-9 _ . ~ - / : %`
(a `scitex-open:` link never holds `%`); link text is HTML-escaped.

## Python

```python
import scitex_notification as stxn

stxn.win_path_link(r"C:\Users\x\My Files\報告.pdf")
# 'file:///C:/Users/x/My%20Files/%E5%A0%B1%E5%91%8A.pdf'
stxn.win_path_link(r"C:\out\a.pdf", scheme="scitex-open")
# 'scitex-open:///C:/out/a.pdf'   (drive-letter paths only; UNC raises ValueError)
stxn.win_path_link(r"C:\out\報告.pdf", scheme="scitex-open")
# 'scitex-open:///b64/Qzovb3V0L-WgseWRii5wZGY'   (base64url of 'C:/out/報告.pdf')
stxn.win_path_link(r"\\nas01\share\dir")      # 'file://nas01/share/dir'
stxn.win_path_link("/home/x/a.pdf")           # ValueError: not a Windows path
```

`stxn.map_posix_path('/home/x/a.pdf', [('/home/x', r'U:\home\x')])`
gives `U:\home\x\a.pdf`; `stxn.local_path_map()` lists this host's pairs.

## Validation

A relative path (two or more separators) only draws a `NoticeWarning`: write
the full path so it becomes a link. A path line is an ordinary item: one line, at most
`NOTICE_MAX_LINE_CHARS` (200) characters, no tab; `reply=True` threads accept
the same lines. A long path that does not fit goes in as its folder.

## Mail clients

`scitex-open:` in Thunderbird on Windows: Thunderbird passes an unknown scheme
to the application Windows has registered for it. With default settings
(`mail.external_protocol_requires_permission` false) it does so without asking;
otherwise it shows an "Open Link" confirmation naming the handler. It decodes
the percent-escapes of non-ASCII characters first, which is why such paths are
sent in the `b64` form. On a machine or phone without a handler the link does
nothing.

`file:`: whether a click opens Explorer is client-dependent, and mail clients
commonly refuse it. For Thunderbird see Bugzilla bug 538122 ("File links doesn't
works in e-mails", REOPENED, https://bugzilla.mozilla.org/show_bug.cgi?id=538122);
the console shows "Security Error: Content at mailbox:///... may not load or
link to file:///...". Do not work around this with a client security setting.

Either way the plain-text part and the link text carry the path as written.
