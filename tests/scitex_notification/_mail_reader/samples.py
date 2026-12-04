"""Real RFC 5322 byte samples (as Japanese mail clients write them) for the reader tests."""

# ISO-2022-JP subject (RFC 2047 B) and a 7-bit ISO-2022-JP text/plain body.
ISO2022JP_PLAIN = (
    b"From: =?ISO-2022-JP?B?GyRCRU9KVRsoQg==?= <taro@example.go.jp>\r\n"
    b"To: ywatanabe@scitex.ai\r\n"
    b"Subject: =?iso-2022-jp?b?GyRCIVpAYkxAPXE4cklVJE4kKjRqJCQhW0NPQ2ZHLhsoQg==?=\r\n"
    b"Date: Fri, 04 Dec 2026 17:50:09 +0900\r\n"
    b"Message-ID: <jis-1@example.go.jp>\r\n"
    b"MIME-Version: 1.0\r\n"
    b'Content-Type: text/plain; charset="ISO-2022-JP"\r\n'
    b"Content-Transfer-Encoding: 7bit\r\n"
    b"\r\n"
    b"\x1b$B$*@$OC$K$J$C$F$*$j$^$9!#\x1b(B\r\n"
    # (1) in NEC row 13: rejected by Python's strict iso2022_jp codec.
    b"\x1b$B-!\x1b(B test\r\n"
)

# multipart/mixed: UTF-8 quoted-printable body, a PDF named with RFC 2231
# (UTF-8, percent-encoded) and a DOCX named with RFC 2047 ISO-2022-JP.
MULTIPART_ATTACHMENTS = (
    b"From: SciTeX <ywatanabe@scitex.ai>\r\n"
    b"To: nyusatsu@example.go.jp, =?UTF-8?B?55Sw5Lit?= <tanaka@example.go.jp>\r\n"
    b"Cc: agent@scitex.ai\r\n"
    b"Subject: =?UTF-8?B?UmU6IOOAkOabuOmhnuaPkOWHuuOAkQ==?=\r\n"
    b"Date: Fri, 04 Dec 2026 16:05:25 +0900\r\n"
    b"Message-ID: <multi-1@scitex.ai>\r\n"
    b"In-Reply-To: <orig-1@example.go.jp>\r\n"
    b"MIME-Version: 1.0\r\n"
    b'Content-Type: multipart/mixed; boundary="BOUNDARY"\r\n'
    b"\r\n"
    b"--BOUNDARY\r\n"
    b"Content-Type: text/plain; charset=utf-8\r\n"
    b"Content-Transfer-Encoding: quoted-printable\r\n"
    b"\r\n"
    b"=E9=96=8B=E6=9C=AD=E3=81=AE=E7=AB=8B=E4=BC=9A=E3=81=84=E3=81=AF=E8=BE=9E=E9=\r\n"
    b"=80=80=E3=81=84=E3=81=9F=E3=81=97=E3=81=BE=E3=81=99=E3=80=82\r\n"
    b"--BOUNDARY\r\n"
    b"Content-Type: application/pdf\r\n"
    b"Content-Transfer-Encoding: base64\r\n"
    b"Content-Disposition: attachment;\r\n"
    b" filename*=UTF-8''%E8%AA%AC%E6%98%8E%E6%9B%B8.pdf\r\n"
    b"\r\n"
    b"JVBERi0xLjQKJSVFT0YK\r\n"
    b"--BOUNDARY\r\n"
    b"Content-Type: application/vnd.openxmlformats-officedocument.wordprocessingml.document;\r\n"
    b' name="=?iso-2022-jp?b?GyRCO0VNTT1xGyhCLmRvY3g=?="\r\n'
    b"Content-Transfer-Encoding: base64\r\n"
    b"Content-Disposition: attachment;\r\n"
    b' filename="=?iso-2022-jp?b?GyRCO0VNTT1xGyhCLmRvY3g=?="\r\n'
    b"\r\n"
    b"UEsDBAo=\r\n"
    b"--BOUNDARY--\r\n"
)

# HTML-only body, base64 Shift_JIS, with a style block that must not leak.
HTML_SJIS = (
    b"From: info@example.co.jp\r\n"
    b"To: ywatanabe@scitex.ai\r\n"
    b"Subject: html\r\n"
    b"Date: Thu, 03 Dec 2026 09:00:00 +0900\r\n"
    b"MIME-Version: 1.0\r\n"
    b"Content-Type: text/html; charset=Shift_JIS\r\n"
    b"Content-Transfer-Encoding: base64\r\n"
    b"\r\n"
    b"PGh0bWw+PGhlYWQ+PHN0eWxlPnB7fTwvc3R5bGU+PC9oZWFkPjxib2R5PjxwPpP8jkSQ4Ja+j5EmYW1wO45k\r\n"
    b"l2yPkTwvcD48YnI+iMiP4zwvYm9keT48L2h0bWw+\r\n"
)

# A forwarded message attached as message/rfc822.
FORWARD_AS_ATTACHMENT = (
    b"From: ywatanabe@scitex.ai\r\n"
    b"To: agent@scitex.ai\r\n"
    b"Subject: Fwd: x\r\n"
    b"MIME-Version: 1.0\r\n"
    b'Content-Type: multipart/mixed; boundary="B2"\r\n'
    b"\r\n"
    b"--B2\r\n"
    b"Content-Type: text/plain; charset=us-ascii\r\n"
    b"\r\n"
    b"see attached\r\n"
    b"--B2\r\n"
    b"Content-Type: message/rfc822\r\n"
    b"Content-Disposition: attachment\r\n"
    b"\r\n"
    b"From: a@example.org\r\n"
    b"Subject: inner\r\n"
    b"\r\n"
    b"inner body\r\n"
    b"--B2--\r\n"
)

# imaplib LIST data as the operator's server returns it (modified UTF-7 names).
LIST_LINES = [
    b'(\\HasNoChildren \\Sent) "/" "Sent"',
    b'(\\HasNoChildren \\Trash) "/" "Trash"',
    b'(\\HasNoChildren \\Junk) "/" "Junk"',
    b'(\\HasNoChildren) "/" "junk"',
    b'(\\HasChildren \\Noselect) "/" "INBOX/KKJ"',
    b'(\\HasNoChildren) "/" "INBOX/KKJ/&dAZTFltmeBR6dmJAACBp2A-"',
    b'(\\HasNoChildren) "/" "Trash/&UkqWZG4IMH8-"',
    (b'(\\HasNoChildren) "/" {11}', b"INBOX/R&-D"),
    b'(\\HasNoChildren) "/" INBOX',
]

# imaplib UID FETCH data: one message with a literal header and a literal
# filename inside BODYSTRUCTURE, then a second message without literals.
FETCH_DATA = [
    (
        b'1 (UID 15832 FLAGS (\\Seen) RFC822.SIZE 2500000 INTERNALDATE "04-Dec-2026 17:50:09 +0900" '
        b'BODYSTRUCTURE (("text" "plain" ("charset" "utf-8") NIL NIL "7bit" 20 1 NIL NIL NIL NIL)'
        b'("application" "pdf" ("name" {21}',
        "説明書_v2.pdf".encode(),
    ),
    (
        b') NIL NIL "base64" 1841664 NIL ("attachment" ("filename*" "UTF-8\'\'%E8%AA%AC%E6%98%8E%E6%9B%B8.pdf")) NIL NIL) '
        b'"mixed" ("boundary" "x") NIL NIL NIL) BODY[HEADER.FIELDS (DATE FROM SUBJECT)] {62}',
        b"Subject: =?UTF-8?B?5bel5LqL?=\r\nFrom: hieida@aist.go.jp\r\n\r\n\r\n",
    ),
    b")",
    b'2 (UID 15833 FLAGS () RFC822.SIZE 900 INTERNALDATE "04-Dec-2026 18:00:00 +0900" '
    b'BODYSTRUCTURE ("text" "plain" ("charset" "us-ascii") NIL NIL "7bit" 3 1 NIL NIL NIL NIL) '
    b'BODY[HEADER.FIELDS (DATE FROM SUBJECT)] ""',
    b")",
]
