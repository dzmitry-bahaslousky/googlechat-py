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
