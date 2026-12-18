"""The dashboard finds the owner's tools (gh) when launchd starts it with the
bare system PATH: without it Fox's PRs could not open (2026-12-11)."""
from estate.ops.dashboard import with_user_bins


def test_user_bins_are_appended_once_and_never_shadow():
    have = {"/home/x/.local/bin", "/opt/homebrew/bin"}
    out = with_user_bins("/usr/bin:/bin", dirs=("/home/x/.local/bin", "/opt/homebrew/bin", "/nope"),
                         exists=have.__contains__)
    assert out == "/usr/bin:/bin:/home/x/.local/bin:/opt/homebrew/bin"
    again = with_user_bins(out, dirs=("/home/x/.local/bin",), exists=have.__contains__)
    assert again == out


def test_a_missing_folder_is_left_out():
    assert with_user_bins("/usr/bin", dirs=("/nope",), exists=lambda d: False) == "/usr/bin"
