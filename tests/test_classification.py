import pytest
from conftest import EN, RU, UK

from vocabulary_collector.errors import DataError
from vocabulary_collector.languages import detect_languages
from vocabulary_collector.models import Video
from vocabulary_collector.sources.youtube.classification import classify
from vocabulary_collector.sources.youtube.overrides import Overrides

UK_TEXT, RU_TEXT = "Їжа та її історія", "Мы были в музее"


def track(language, origin="automatic"):
    return {"language": language, "origin": origin, "formats": ["vtt"]}


@pytest.mark.parametrize("fields, tracks, expected", [
    ({"audio_language": "uk"}, None, "target"),
    ({"audio_language": "uk-UA"}, [track("uk")], "target"),
    ({"audio_language": "ru", "title": RU_TEXT}, None, "other"),
    ({"audio_language": "en"}, None, "other"),
    ({"audio_language": "zxx"}, None, "unknown"),
    ({}, [track("uk")], "target"),
    ({"title": UK_TEXT}, None, "target"),
    ({"title": RU_TEXT}, None, "other"),
    ({"title": f"{UK_TEXT} / {RU_TEXT} эхо, объём, крыша, мыши"}, None, "mixed"),
    ({"title": "A walk in the park"}, None, "other"),
    ({"title": "Park Walk 2026"}, None, "unknown"),
    ({"title": "A walk in the park", "audio_language": "uk"}, None, "target"),
    ({"title": "A walk in the park", "description": UK_TEXT}, None, "target"),
    ({"title": "A walk in the park", "language": "uk"}, None, "target"),
    ({"title": "Чому трава зелена"}, None, "target"),
    ({"title": "Чому трава зелена | What is this"}, None, "target"),
    ({"title": "Дорога между домами"}, None, "other"),
    ({"title": "Парк московских поэтов"}, None, "other"),
    ({}, None, "unknown"),
])
def test_classification(fields, tracks, expected):
    assert classify(Video(UK, **fields), "uk", tracks=tracks).classification == expected


def test_confidence_and_evidence():
    spoken = classify(Video(UK, audio_language="uk", title=UK_TEXT), "uk", tracks=[track("uk")])
    written = classify(Video(UK, title=UK_TEXT), "uk")
    assert spoken.confidence > written.confidence and not spoken.needs_review
    assert [item["signal"] for item in spoken.evidence] == ["automatic_captions", "audio_language", "title"]


def test_translated_subtitles_say_nothing_about_the_spoken_language():
    english = Video(EN, audio_language="en")
    tracks = [track("en"), track("uk", "translated"), track("uk", "manual")]
    assert classify(english, "uk", tracks=tracks).classification == "other"
    assert classify(Video(EN), "uk", tracks=[track("uk", "translated")]).classification == "unknown"


def test_contradicting_sources_go_to_review():
    assert classify(Video(UK, audio_language="ru"), "uk", tracks=[track("uk")]).needs_review
    declared = classify(Video(UK, audio_language="ru", title=UK_TEXT), "uk")
    assert declared.classification == "other" and declared.needs_review


def test_a_transcript_tells_predominant_from_mixed():
    video = Video(UK, audio_language="uk")
    assert classify(video, "uk", transcript="їжа її " * 8 + "мы ").classification == "target"
    assert classify(video, "uk", transcript="її " * 8 + "мы " * 4).classification == "predominantly_target"
    assert classify(video, "uk", transcript="її " * 8 + "мы " * 14).classification == "mixed"


def test_other_target_languages():
    assert classify(Video(EN, title="A walk in the park"), "en").classification == "target"
    assert classify(Video(EN, audio_language="de-AT"), "de").classification == "target"
    assert classify(Video(UK, title=UK_TEXT), "ru").classification == "other"


def test_letters_shared_with_other_alphabets_prove_nothing():
    assert detect_languages("Ў хаце ёсць хлеб і сыр") == {}
    assert detect_languages("Привет") == {} and detect_languages(None) == {}


def test_manual_classification_survives_a_refresh(space, export):
    space().import_likes(export())
    current = space()
    current.overrides.set(RU, language="uk", classification="mixed", note="checked")
    current.overrides.save(current.overrides_path)
    before = current.overrides_path.read_bytes()
    space().import_likes(export(at="2026-02-01T00:00:00Z"))
    result = space().classify()[RU]
    assert (result.classification, result.manual, result.needs_review) == ("mixed", True, False)
    assert space().overrides_path.read_bytes() == before
    # The decision was about Ukrainian: another target is classified on its own.
    assert not space(language="ru").classify()[RU].manual


def test_setting_one_decision_keeps_the_others():
    overrides = Overrides()
    overrides.set(UK, language="uk", classification="target", note="why")
    overrides.set(UK, processing="fully_processed")
    assert overrides.classification(UK, "uk") == "target" and overrides.videos[UK].note == "why"


def test_exclusion_rules():
    overrides = Overrides()
    overrides.add_rule("title", "example course")
    overrides.add_rule("tags", "lesson", "course material")
    course, tagged = Video(UK, title="EXAMPLE Course, unit 1"), Video(RU, tags=["Lesson 3"])
    assert "example course" in overrides.exclusion(course)
    assert overrides.exclusion(tagged) == "course material"
    assert overrides.exclusion(Video(EN, title="Walk")) is None
    overrides.set(UK, excluded=False)
    assert overrides.exclusion(course) is None


@pytest.mark.parametrize("call", [
    lambda o: o.add_rule("title", "  "), lambda o: o.add_rule("duration", "x"),
    lambda o: o.set("short", excluded=True), lambda o: o.set(UK, language="uk", classification="maybe"),
    lambda o: o.set(UK, processing="done"), lambda o: o.set(UK, classification="target"),
])
def test_invalid_decisions_are_refused(call):
    overrides = Overrides()
    with pytest.raises(DataError):
        call(overrides)
    assert not overrides.videos and not overrides.rules
