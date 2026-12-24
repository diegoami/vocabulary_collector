import tomllib
from pathlib import Path

import pytest

from vocabulary_collector import Workspace, load_config
from vocabulary_collector.config import SETTINGS, config_file, default_data_dir
from vocabulary_collector.errors import ConfigError


def write(tmp_path, text):
    path = tmp_path / "config.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_precedence_is_arguments_environment_file_default(tmp_path):
    file = write(tmp_path, 'language = "pl"\ntranslation_language = "de"\nyoutube_profile = "from-file"\n')
    environ = {"VOCABULARY_LANGUAGE": "cs", "YOUTUBE3_PROFILE": "from-env"}
    config = load_config({"language": "uk", "translation_language": None}, environ, file)
    assert (config.language, config.youtube_profile, config.translation_language) == ("uk", "from-env", "de")
    assert [config.origins[name] for name in ("language", "youtube_profile", "translation_language", "repository")] == [
        "command line", "environment", "configuration file", "default"]
    assert load_config({}, {}, write(tmp_path, "")).translation_language == "en"


def test_an_empty_environment_variable_is_not_set(tmp_path):
    config = load_config({}, {"VOCABULARY_LANGUAGE": ""}, write(tmp_path, 'language = "pl"'))
    assert config.language == "pl"


def test_no_target_language_is_assumed():
    with pytest.raises(ConfigError, match="VOCABULARY_LANGUAGE"):
        load_config({}, {}).require("language")


@pytest.mark.parametrize("text, message", [
    ("langauge = 'uk'", "unknown setting langauge"), ("language = 3", "nonempty string"),
    ("language = 'Ukrainian'", "language code"), ("language =", "TOML"),
])
def test_invalid_files_are_refused(tmp_path, text, message):
    with pytest.raises(ConfigError, match=message):
        load_config({}, {}, write(tmp_path, text))


def test_a_named_file_must_exist(tmp_path):
    with pytest.raises(ConfigError, match="does not exist"):
        load_config({}, {"VOCABULARY_CONFIG_FILE": str(tmp_path / "none.toml")})


def test_paths_in_the_file_are_relative_to_it(tmp_path):
    config = load_config({}, {}, write(tmp_path, 'data_dir = "private"'))
    assert config.data_dir == tmp_path / "private"
    assert config.youtube_subtitles_dir == tmp_path / "private" / "youtube" / "subtitles"


def test_platform_folders():
    linux = {"XDG_CONFIG_HOME": "/c", "XDG_DATA_HOME": "/d"}
    windows = {"APPDATA": "/roaming", "LOCALAPPDATA": "/local"}
    assert config_file(linux, windows=False) == Path("/c/vocabulary-collector/config.toml")
    assert default_data_dir(linux, windows=False) == Path("/d/vocabulary-collector")
    assert config_file(windows, windows=True) == Path("/roaming/vocabulary-collector/config.toml")
    assert default_data_dir(windows, windows=True) == Path("/local/vocabulary-collector")
    assert default_data_dir({}, windows=False) == Path.home() / ".local/share/vocabulary-collector"


@pytest.mark.parametrize("setting", ["data_dir", "youtube_subtitles_dir"])
def test_private_data_is_refused_inside_a_git_repository(tmp_path, setting):
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    settings = {"data_dir": tmp_path / "private", setting: tmp_path / "repo" / "deep" / "data"}
    with pytest.raises(ConfigError, match="inside the Git repository"):
        Workspace(load_config(settings, {}))
    assert not (tmp_path / "repo" / "deep").exists()


def test_env_example_names_every_variable_and_holds_no_value():
    root = Path(__file__).parent.parent
    lines = [line.lstrip("# ") for line in (root / ".env.example").read_text(encoding="utf-8").splitlines() if "=" in line]
    names = {line.split("=")[0] for line in lines}
    assert {variable for variable, _ in SETTINGS.values()} <= names
    assert not [line for line in lines if any(word in line for word in ("SECRETS", "JSON")) and line.split("=")[1].strip()]


def test_the_base_package_has_no_dependencies():
    project = tomllib.loads((Path(__file__).parent.parent / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["dependencies"] == []
