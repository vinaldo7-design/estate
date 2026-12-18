"""Each agent's form of address, pinned (decision 0219, Mr Nair's interview, 2026-12-13).

Fox calls the owner Mr Nair and answers to Lucius or Fox; Gordon calls him
Vinay; Donna calls him Vinny; Alfred calls him Master Nair. Each shipped
persona stays under its token cap, and an unedited live copy of the old
default is refreshed to the new one.
"""
from pathlib import Path

from estate.gateway import call
from estate.ops.manifest import estimate
from estate.runtime import agents


def _shipped(name: str) -> str:
    return (agents.PERSONAS / agents.profile(name).persona).read_text(encoding="utf-8")


def _address_line(text: str) -> str:
    lines = [ln for ln in text.splitlines() if ln.startswith("Address:")]
    assert len(lines) == 1, lines
    return lines[0]


def test_fox_calls_the_owner_mr_nair_and_answers_to_lucius_or_fox():
    fox = _shipped(agents.FOX)
    assert fox.startswith("You are Fox,")
    assert "- Mr Nair, almost always." in fox
    assert "Never Master Nair: that is Alfred's." in fox
    assert "- Yourself: Lucius or Fox, interchangeably. You answer to either." in fox


def test_gordon_calls_the_owner_vinay():
    line = _address_line(_shipped(agents.GORDON))
    assert line == ("Address: Vinay as Vinay, Alfred as Alfred, Fox as Fox, Donna as Donna. "
                    "You answer to Commissioner or Gordon.")
    assert "Mr Nair" not in _shipped(agents.GORDON)


def test_donna_calls_the_owner_vinny():
    line = _address_line(_shipped(agents.ORACLE))
    assert line.startswith("Address: Vinay as Vinny,")


def test_alfred_calls_the_owner_master_nair():
    # Alfred's SOUL.md lives in the owner's home, not the repository; what
    # the repository ships for him is his call greetings.
    for part in ("morning", "afternoon", "evening", "night"):
        assert any("Master Nair" in g for g in call.GREETINGS[part]), part
    assert not any("Master Nair" in g for g in call.FOX_GREETINGS)


def test_each_persona_fits_its_cap():
    for name in (agents.FOX, agents.GORDON, agents.ORACLE):
        p = agents.profile(name)
        assert p.persona_tokens == 500
        assert estimate(_shipped(name).strip()) <= p.persona_tokens, name


def test_the_dashboard_call_greets_gordon_as_vinay_and_donna_as_vinny():
    js = (Path(call.__file__).resolve().parents[1] / "ops" / "static" / "js" / "call.js").read_text(encoding="utf-8")
    assert 'gordon: "Gordon. Go ahead, Vinay."' in js
    assert "Donna here, Vinny." in js and "Donna here, Mr Nair." not in js
    phone = (Path(call.__file__).resolve().parents[1] / "ops" / "static" / "phone" / "phone.js").read_text(encoding="utf-8")
    assert 'gordon: "Gordon. Go ahead, Vinay."' in phone
    assert call.GORDON_GREETINGS and all("Vinay" in g and "Mr Nair" not in g for g in call.GORDON_GREETINGS)


# Decision 0262: the line each texting persona gained, introducing itself in a text
FOX_INTRO = (' Introduce yourself naturally in the first line, in your own words ("Hello Sam, '
             'Lucius here, Mr Nair\'s engineer."), so they know it isn\'t him. No code adds a label '
             'for you, and a text that does not name you is refused.')
DONNA_INTRO = (' Introduce yourself naturally in the first line, in your own words ("Hi Sana, '
               'it\'s Donna, Vinay\'s researcher."), so they know it isn\'t him. No code adds a label '
               'for you, and a text that does not name you is refused.')


# Decision 0272: Gordon names what done looks like and how to check it
GORDON_RULE = "Name the fault, where it is, what done looks like and how to check it. Do not write the code."
GORDON_RULE_WAS = "Do not suggest the fix. Name the fault and where it is."


def test_an_unedited_old_default_is_refreshed(tmp_path):
    old = {"FOX.md": ("23a58b273d55ac1e53d14dfde95a77e8afb3e87d0c8799a109742c6804c007ee",
                      "69dde4c69c979af0b99db82a698dc14c00d199b3c2937b9a93d35349640de115",
                      "939662000f851616239e6bc07fa4cfee04375c62d8a5ef5c756398e9d09dbbac"),
           "GORDON.md": ("7dd6cd900b5e0fc3616f8a712d4801f093ffe47c5c6e436277b09f06015b5c95",
                         "0919404815324ceebf91d8697b226a14a3ff26f3902f1c2faa15e79aacaaac28"),
           "ORACLE.md": ("a5aa3c3d95a73edb37cee975330d5d12df200a442dcfd5bd3c6c7b6c0be96161",)}
    for persona, shas in old.items():
        for sha in shas:
            assert sha in agents.OLD_DEFAULTS[persona]
        assert agents._sha((agents.PERSONAS / persona).read_bytes()) not in agents.OLD_DEFAULTS[persona]
    # A live copy that is an old default, unedited, becomes the new default on read.
    gordon_was = ((GORDON_RULE, GORDON_RULE_WAS), ("Vinay as Vinay,", "Vinay as Mr Nair,"))
    for name, persona, pairs in ((agents.GORDON, "GORDON.md", gordon_was[:1]),
                                 (agents.GORDON, "GORDON.md", gordon_was),
                                 (agents.FOX, "FOX.md", ((FOX_INTRO, ""),)),
                                 (agents.ORACLE, "ORACLE.md", ((DONNA_INTRO, ""),))):
        live = tmp_path / "agents" / name / persona
        live.parent.mkdir(parents=True, exist_ok=True)
        shipped = was = _shipped(name)
        for new, before in pairs:
            was = was.replace(new, before)
        live.write_text(was, encoding="utf-8")
        assert agents._sha(live.read_bytes()) in agents.OLD_DEFAULTS[persona]
        assert pairs[0][0] in agents.persona(tmp_path, name)
        assert live.read_text(encoding="utf-8") == shipped
