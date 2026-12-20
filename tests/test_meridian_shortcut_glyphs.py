from ricebowl.de.meridian_settings import shortcut_glyphs


def test_modifiers_become_symbols_and_empty_is_off():
    assert shortcut_glyphs("W-C-q") == "⌘⌃Q"
    assert shortcut_glyphs("C-Up") == "⌃↑"
    assert shortcut_glyphs("W-space") == "⌘ Space"
    assert shortcut_glyphs("F4") == "F4"
    assert shortcut_glyphs("") == "Off"


def test_bare_super_is_the_command_key():
    assert shortcut_glyphs("Super_L") == "⌘"
