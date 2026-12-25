"""crosslist.py: which codes are one course, and which only share a room."""

from conftest import make_course, make_section

from crosslist import link_courses, similar

MWF = [["MWF", "1000", "1050", "CF", "115"]]
TERMS = ("202440", "202540")


def link(*courses):
    by_id = {c["id"]: c for c in courses}
    return by_id, link_courses(by_id)


def test_banner_cross_list_group():
    title = "Energy and Environment"
    courses, groups = link(
        make_course("ENRG 482", title, sections=[make_section(t, xlist="AB") for t in TERMS]),
        make_course("ESCI 482", title, sections=[make_section(t, xlist="AB") for t in TERMS]))
    assert groups == [["ENRG 482", "ESCI 482"]]
    assert courses["ESCI 482"]["canon"] == "ENRG 482"
    assert courses["ESCI 482"]["sections"][0]["with"] == ["ENRG 482"]
    assert "xlist" not in courses["ESCI 482"]["sections"][0]


def test_two_levels_by_instructor_and_times():
    """Banner gives GEOL 497T and 597T no group code; the lower level leads."""
    courses, groups = link(
        make_course("GEOL 597T", "Tectonics", sections=[make_section(t, ["Doe, Jo"], MWF) for t in TERMS]),
        make_course("GEOL 497T", "Tectonics", sections=[make_section(t, ["Doe, Jo"], MWF) for t in TERMS]))
    assert groups == [["GEOL 497T", "GEOL 597T"]]
    assert courses["GEOL 597T"]["canon"] == "GEOL 497T"


def test_shared_instructor_and_times_under_different_titles():
    """Taught together, so each section names the other, but not one course."""
    courses, groups = link(
        make_course("ART 301", "Ceramics", sections=[make_section(t, ["Doe, Jo"], MWF) for t in TERMS]),
        make_course("DNC 310", "Choreography", sections=[make_section(t, ["Doe, Jo"], MWF) for t in TERMS]))
    assert groups == []
    assert courses["ART 301"]["sections"][0]["with"] == ["DNC 310"]
    assert courses["ART 301"]["same"] == []


def test_unscheduled_sections_never_match():
    """Independent study has no days or times, so an instructor alone is no match."""
    tba = [["", None, None, None, None]]
    courses, groups = link(
        make_course("BIOL 400", "Independent Study", sections=[make_section("202540", ["Doe, Jo"], tba)]),
        make_course("CHEM 400", "Independent Study", sections=[make_section("202540", ["Doe, Jo"], tba)]))
    assert groups == []
    assert "with" not in courses["BIOL 400"]["sections"][0]


def test_undergraduate_sequence_in_one_subject():
    """MUS 212 and 312 meet together but are taken in turn."""
    _, groups = link(*(
        make_course(k, "Applied Instruction: Piano", sections=[make_section(t, xlist="P1") for t in TERMS])
        for k in ("MUS 212", "MUS 312")))
    assert groups == []


def test_taught_together_less_than_half_the_time():
    terms = ("202340", "202440", "202540")
    _, groups = link(
        make_course("HIST 390", "Labor History", sections=[
            make_section(t, xlist="Q" if t == "202540" else None) for t in terms]),
        make_course("ECON 390", "Labor History", sections=[make_section("202540", xlist="Q")]))
    assert groups == []


def test_catalog_says_also_offered_as():
    """MATH 346 is scheduled only as EECE 346."""
    courses, groups = link(
        make_course("MATH 346", "Probability", desc="Counting. Also offered as EECE 346."),
        make_course("EECE 346", "Probability", desc="Counting. Also offered as MATH 346.",
                    sections=[make_section("202540")]))
    assert groups == [["EECE 346", "MATH 346"]]
    assert courses["MATH 346"]["canon"] == "EECE 346"  # the code it is offered under


def test_one_sided_catalog_note_to_a_generic_course():
    _, groups = link(
        make_course("PLSC 437", "Politics in Ghana", desc="Travel. Also offered as SOC 437."),
        make_course("SOC 437", "Faculty-Led Study Abroad"))
    assert groups == []


def test_similar_titles():
    assert similar("Sustain Design", "Sustainable Design") == 1.0
    assert similar("Skiing I", "Skiing II") == 0.0
    assert similar("Advanced Limnology", "Limnology") == 1.0
    assert similar("Ceramics", "Choreography") == 0.0
