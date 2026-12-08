from googlechat._format import format_text
from googlechat._proto import googlechat_pb2 as gc


def test_google_chat_markup_is_sent_as_is():
    # The server formats these itself (checked live), so they must stay.
    text = "*bold* _it_ ~st~ `code`\n- item\n```\nblock\n```"
    out = format_text(text)
    assert (out.text, out.annotations) == (text, [])


def test_markdown_double_markers_become_single():
    assert format_text("**Notes** and ~~old~~, **Где _теряем_ время**").text == (
        "*Notes* and ~old~, *Где _теряем_ время*")


def test_double_markers_inside_words_code_or_with_spaces_stay():
    text = "a**b**c, 2 ** 3 ** 4, `x **y** z`, ```\n**z**\n```, ** spaced **"
    assert format_text(text).text == text


def test_mentions():
    out = format_text("hi <users/123> and <user/456>, <users/all>",
                      {"123": "Ann", "456": "Bob"})
    assert out.text == "hi @Ann and @Bob, @all"
    assert out.user_ids == {"123", "456"}
    ann, bob, everyone = out.annotations
    assert (ann.type, ann.start_index, ann.length) == (gc.USER_MENTION, 3, 4)
    assert ann.user_mention_metadata.id.id == "123"
    assert ann.user_mention_metadata.type == gc.UserMentionMetadata.MENTION
    assert (bob.start_index, bob.length) == (12, 4)
    assert everyone.user_mention_metadata.type == gc.UserMentionMetadata.MENTION_ALL
    assert not everyone.user_mention_metadata.HasField("id")


def test_mention_inside_bold_and_offsets_in_utf16_units():
    # The emoji takes two UTF-16 units; the "**" -> "*" rewrite shifts the rest.
    out = format_text("🚨 **ping <users/1>**", {"1": "Ann"})
    assert out.text == "🚨 *ping @Ann*"
    (a,) = out.annotations
    assert (a.start_index, a.length) == (9, 4)


def test_mentions_inside_code_stay():
    out = format_text("`<users/1>`")
    assert (out.text, out.annotations, out.user_ids) == ("`<users/1>`", [], set())


def test_markdown_links_become_link_annotations():
    url = "https://jira.example.com/browse/TB-1"
    out = format_text(f"- bug: [TB-1]({url}), [wiki](https://w.org/A_(b)) end")
    assert out.text == "- bug: TB-1, wiki end"
    tb, wiki = out.annotations
    assert (tb.type, tb.start_index, tb.length) == (gc.URL, 7, 4)
    assert tb.url_metadata.url.url == url
    assert tb.url_metadata.url_source == gc.UrlMetadata.RICH_TEXT
    assert (wiki.start_index, wiki.length) == (13, 4)
    assert wiki.url_metadata.url.url == "https://w.org/A_(b)"


def test_link_text_keeps_markup_and_offsets_in_utf16_units():
    out = format_text("🚨 **[TB-1](https://x.io)** [**hot**](https://y.io)")
    assert out.text == "🚨 *TB-1* *hot*"
    tb, hot = out.annotations
    assert (tb.start_index, tb.length) == (4, 4)
    assert (hot.start_index, hot.length) == (10, 5)


def test_non_links_and_links_in_code_stay():
    text = "[a](not a url) [b](ftp://x) [](https://x.io) `[c](https://x.io)`"
    assert (format_text(text).text, format_text(text).annotations) == (text, [])
