from uhb.replies import code_block, error_embed, result


def test_short_text_has_no_attachment():
    reply = result("Title", "text")
    assert reply["embed"].description == "text"
    assert "file" not in reply


def test_long_text_is_attached_in_full():
    text = "é" * 9000
    reply = result("Title", text, code=True, filename="all.txt")
    assert len(reply["embed"].description) <= 4096
    assert reply["file"].filename == "all.txt"
    assert reply["file"].fp.read().decode() == text


def test_a_code_block_can_not_be_closed_by_its_text():
    assert code_block("a```b").count("```") == 2


def test_escaping_does_not_make_the_embed_too_long():
    text = "`" * 3900
    reply = result("Title", text, code=True)
    assert len(reply["embed"].description) <= 4096
    assert reply["file"].fp.read().decode() == text


def test_long_titles_and_errors_fit():
    assert len(result("t" * 500, "text")["embed"].title) == 256
    assert len(error_embed("e" * 9000).description) <= 4096
