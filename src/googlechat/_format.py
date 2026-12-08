"""Prepare message text for Google Chat's own markup.

Google's server formats a message itself from markers in its text: *bold*,
_italic_, ~strike~, `code`, ```code block``` and "- " list lines (checked live
2026-12-01 for new threads, replies and edits). Formatting annotations a client
sends are dropped, so we leave those markers in the text. Two things the server
does not understand, and which writers (Claude especially) use, are fixed here:

- Markdown's **bold** and ~~strike~~ become *bold* and ~strike~.
- <users/123> becomes "@Name" plus a mention annotation, which the server keeps;
  <users/all> mentions everyone. Annotation offsets count UTF-16 code units
  (checked live 2026-11-30 against mentions after emoji).
- Markdown's [text](https://url) becomes "text" plus a link annotation, as the
  web client makes for a custom link (checked live 2026-12-08). Only http(s)
  links; anything else stays as written.

Text inside `code` and ```code blocks``` is left alone.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ._proto import googlechat_pb2 as gc

_TOKEN = re.compile(
    r"(?P<code>```.*?```|`[^`\n]+`)"
    r"|<users?/(?P<user>\d+|all)>"
    # Markdown link; the URL may hold one level of parentheses (Wikipedia's).
    r"|\[(?P<label>[^\[\]\n]+)\]\((?P<url>https?://(?:[^\s()]|\([^\s()]*\))+)\)"
    # Markdown double markers, not glued to a word, no space just inside.
    r"|(?<![\w*~])(?P<mark>\*\*|~~)(?P<body>[^\s*~](?:[^\n]*?\S)?)(?P=mark)(?!\w)",
    re.S,
)


def _u16(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2


@dataclass
class Formatted:
    text: str
    annotations: list[gc.Annotation]
    user_ids: set[str] = field(default_factory=set)  # every <users/ID> mentioned


def format_text(text: str, names: dict[str, str] | None = None) -> Formatted:
    """Rewrite `text` for Google Chat (see module doc). `names` maps user ids to
    display names for mentions ("@Ann"); a missing one shows the id."""
    names = names or {}
    parts: list[str] = []
    pos = 0  # length of the output so far, in UTF-16 units
    annotations: list[gc.Annotation] = []
    user_ids: set[str] = set()

    def add(s: str) -> None:
        nonlocal pos
        parts.append(s)
        pos += _u16(s)

    def walk(s: str) -> None:
        at = 0
        for m in _TOKEN.finditer(s):
            add(s[at:m.start()])
            at = m.end()
            if m["code"] is not None:
                add(m["code"])
            elif m["mark"] is not None:
                add(m["mark"][0])
                walk(m["body"])
                add(m["mark"][0])
            elif m["url"] is not None:
                link(m["label"], m["url"])
            else:
                mention(m["user"])
        add(s[at:])

    def mention(user_id: str) -> None:
        start = pos
        meta = gc.UserMentionMetadata()
        if user_id == "all":
            add("@all")
            meta.type = gc.UserMentionMetadata.MENTION_ALL
        else:
            user_ids.add(user_id)
            add("@" + names.get(user_id, user_id))
            meta.type = gc.UserMentionMetadata.MENTION
            meta.id.id = user_id
        annotations.append(gc.Annotation(
            type=gc.USER_MENTION, start_index=start, length=pos - start,
            user_mention_metadata=meta))

    def link(label: str, url: str) -> None:
        start = pos
        walk(label)
        meta = gc.UrlMetadata(url_source=gc.UrlMetadata.RICH_TEXT)
        meta.url.url = url
        annotations.append(gc.Annotation(
            type=gc.URL, start_index=start, length=pos - start, url_metadata=meta))

    walk(text)
    return Formatted("".join(parts), annotations, user_ids)
