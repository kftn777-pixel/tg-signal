import captions


def test_scrolling_captions_only_new_words():
    k = ("u", "c")
    captions.LAST.pop(k, None)
    assert captions.new_part(k, "каждому из вас. Вот") == "каждому из вас вот"
    assert captions.new_part(k, "из вас. Вот сегодня открываю покупку") == "сегодня открываю покупку"
    assert captions.new_part(k, "из вас. Вот сегодня открываю покупку") == ""
    assert captions.new_part(k, "Совсем новая фраза про продажу") == "совсем новая фраза про продажу"
