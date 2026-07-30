"""Tests for scripts/navi_setup.py.

Run with:

    uv run --with pytest --with pyyaml pytest scripts/test_navi_setup.py

Every test that touches the filesystem is pointed at pytest's ``tmp_path`` (or a
``HOME`` monkeypatched to it), so the suite never reads or writes the real
``~/.config/navi/``. ``navi`` itself is never invoked; the one function that
shells out is exercised with ``subprocess.run`` patched.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
import yaml

SCRIPT = Path(__file__).parent / "navi_setup.py"


def _load_script() -> object:
    """Import navi_setup.py by path; it is a PEP 723 script, not a package."""
    spec = importlib.util.spec_from_file_location("navi_setup", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["navi_setup"] = module
    spec.loader.exec_module(module)
    return module


navi_setup = _load_script()


@pytest.fixture
def fake_home(monkeypatch, tmp_path):
    """Point HOME at a temp dir and clear any real NAVI_CONFIG override."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("NAVI_CONFIG", raising=False)
    return tmp_path


# --------------------------------------------------------------------------
# config_path
# --------------------------------------------------------------------------


def test_config_path_honours_navi_config_env_var(monkeypatch, tmp_path):
    override = tmp_path / "custom" / "navi.yaml"
    monkeypatch.setenv("NAVI_CONFIG", str(override))
    assert navi_setup.config_path() == override


def test_config_path_defaults_under_dot_config(fake_home):
    expected = fake_home / ".config" / "navi" / "config.yaml"
    assert navi_setup.config_path() == expected


# --------------------------------------------------------------------------
# build_config
# --------------------------------------------------------------------------


def test_build_config_includes_navi_default_cheats_dir(fake_home):
    paths = navi_setup.build_config()["cheats"]["paths"]
    assert str(fake_home / ".local" / "share" / "navi" / "cheats") in paths


def test_build_config_expands_tilde_in_extra_paths(fake_home):
    paths = navi_setup.build_config(["~/dev/bossjones/navi-cheatsheets"])["cheats"][
        "paths"
    ]
    assert str(fake_home / "dev" / "bossjones" / "navi-cheatsheets") in paths


def test_build_config_leaves_no_unexpanded_tildes(fake_home):
    paths = navi_setup.build_config(["~/dev/bossjones/navi-cheatsheets"])["cheats"][
        "paths"
    ]
    assert not [p for p in paths if p.startswith("~")]


def test_build_config_does_not_duplicate_the_default_path(fake_home):
    paths = navi_setup.build_config(["~/.local/share/navi/cheats"])["cheats"]["paths"]
    assert len(paths) == len(set(paths))


def test_build_config_sets_the_three_style_colors(fake_home):
    style = navi_setup.build_config()["style"]
    assert {"tag", "comment", "snippet"} <= set(style)
    assert all("color" in section for section in style.values())


def test_build_config_sets_finder_overrides(fake_home):
    assert "overrides" in navi_setup.build_config()["finder"]


# --------------------------------------------------------------------------
# backup_existing
# --------------------------------------------------------------------------


def test_backup_existing_returns_none_when_file_absent(tmp_path):
    assert navi_setup.backup_existing(tmp_path / "config.yaml") is None


def test_backup_existing_copies_content_to_timestamped_sibling(tmp_path):
    original = tmp_path / "config.yaml"
    original.write_text("finder:\n  command: fzf\n")

    backup = navi_setup.backup_existing(original)

    assert backup is not None
    assert backup.parent == tmp_path
    assert backup.name.startswith("config.yaml.bak.")
    assert backup.read_text() == "finder:\n  command: fzf\n"


def test_backup_existing_leaves_the_original_in_place(tmp_path):
    original = tmp_path / "config.yaml"
    original.write_text("hello\n")

    navi_setup.backup_existing(original)

    assert original.read_text() == "hello\n"


def test_backup_existing_does_not_clobber_an_earlier_backup(tmp_path):
    """Two runs in the same second must not collapse onto one backup file."""
    original = tmp_path / "config.yaml"

    original.write_text("first\n")
    first = navi_setup.backup_existing(original)
    original.write_text("second\n")
    second = navi_setup.backup_existing(original)

    assert first != second
    assert first.read_text() == "first\n"
    assert second.read_text() == "second\n"


# --------------------------------------------------------------------------
# write_config
# --------------------------------------------------------------------------


def test_write_config_creates_missing_parent_directories(tmp_path):
    target = tmp_path / "nested" / "navi" / "config.yaml"

    navi_setup.write_config(target, {"finder": {"command": "fzf"}})

    assert target.exists()


def test_write_config_writes_yaml_that_parses_back_identically(fake_home, tmp_path):
    target = tmp_path / "config.yaml"
    config = navi_setup.build_config(["~/cheats"])

    navi_setup.write_config(target, config)

    assert yaml.safe_load(target.read_text()) == config


def test_write_config_backs_up_an_existing_file(tmp_path):
    target = tmp_path / "config.yaml"
    target.write_text("old: true\n")

    backup = navi_setup.write_config(target, {"new": True})

    assert backup is not None
    assert backup.read_text() == "old: true\n"
    assert yaml.safe_load(target.read_text()) == {"new": True}


def test_write_config_returns_none_when_nothing_needed_backing_up(tmp_path):
    assert navi_setup.write_config(tmp_path / "config.yaml", {"a": 1}) is None


# --------------------------------------------------------------------------
# add_repo
# --------------------------------------------------------------------------


def test_add_repo_shells_out_to_navi_repo_add(monkeypatch):
    commands = []
    monkeypatch.setattr(
        navi_setup.subprocess, "run", lambda cmd, **kw: commands.append((cmd, kw))
    )

    navi_setup.add_repo("bossjones/navi-cheatsheets")

    assert commands[0][0] == ["navi", "repo", "add", "bossjones/navi-cheatsheets"]


def test_add_repo_raises_on_navi_failure(monkeypatch):
    monkeypatch.setattr(
        navi_setup.subprocess,
        "run",
        lambda cmd, **kw: (_ for _ in ()).throw(OSError("boom")),
    )

    with pytest.raises(OSError):
        navi_setup.add_repo("bossjones/navi-cheatsheets")


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------


@pytest.fixture
def navi_installed(monkeypatch):
    monkeypatch.setattr(navi_setup.shutil, "which", lambda _: "/opt/homebrew/bin/navi")


@pytest.fixture
def recorded_commands(monkeypatch):
    commands: list[list[str]] = []
    monkeypatch.setattr(
        navi_setup.subprocess, "run", lambda cmd, **kw: commands.append(cmd)
    )
    return commands


def test_main_exits_non_zero_when_navi_is_missing(fake_home, monkeypatch, capsys):
    monkeypatch.setattr(navi_setup.shutil, "which", lambda _: None)

    assert navi_setup.main(["--force"]) == 1
    assert "brew install navi" in capsys.readouterr().out


def test_main_writes_no_config_when_navi_is_missing(fake_home, monkeypatch):
    monkeypatch.setattr(navi_setup.shutil, "which", lambda _: None)

    navi_setup.main(["--force"])

    assert not (fake_home / ".config" / "navi" / "config.yaml").exists()


def test_main_writes_the_config_file(fake_home, navi_installed, recorded_commands):
    assert navi_setup.main(["--force"]) == 0

    written = fake_home / ".config" / "navi" / "config.yaml"
    assert yaml.safe_load(written.read_text())["cheats"]["paths"]


def test_main_registers_this_repo_with_navi(
    fake_home, navi_installed, recorded_commands
):
    navi_setup.main(["--force"])

    assert ["navi", "repo", "add", "bossjones/navi-cheatsheets"] in recorded_commands


def test_main_threads_extra_cheats_paths_into_the_config(
    fake_home, navi_installed, recorded_commands
):
    navi_setup.main(["--force", "--cheats-path", "~/dev/bossjones/navi-cheatsheets"])

    written = fake_home / ".config" / "navi" / "config.yaml"
    paths = yaml.safe_load(written.read_text())["cheats"]["paths"]
    assert str(fake_home / "dev" / "bossjones" / "navi-cheatsheets") in paths


def test_main_aborts_without_writing_when_user_declines_overwrite(
    fake_home, navi_installed, recorded_commands, monkeypatch
):
    config = fake_home / ".config" / "navi" / "config.yaml"
    config.parent.mkdir(parents=True)
    config.write_text("original: true\n")
    monkeypatch.setattr(navi_setup, "_is_interactive", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: "n")

    assert navi_setup.main([]) == 1
    assert config.read_text() == "original: true\n"
    assert recorded_commands == []


def test_main_never_prompts_when_force_is_passed(
    fake_home, navi_installed, recorded_commands, monkeypatch
):
    config = fake_home / ".config" / "navi" / "config.yaml"
    config.parent.mkdir(parents=True)
    config.write_text("original: true\n")
    monkeypatch.setattr(navi_setup, "_is_interactive", lambda: True)

    def _explode(_prompt):
        raise AssertionError("--force must not prompt")

    monkeypatch.setattr("builtins.input", _explode)

    assert navi_setup.main(["--force"]) == 0


def test_main_does_not_prompt_when_stdin_is_not_a_tty(
    fake_home, navi_installed, recorded_commands, monkeypatch
):
    """Non-interactive runs proceed: the backup makes it non-destructive."""
    config = fake_home / ".config" / "navi" / "config.yaml"
    config.parent.mkdir(parents=True)
    config.write_text("original: true\n")
    monkeypatch.setattr(navi_setup, "_is_interactive", lambda: False)

    def _explode(_prompt):
        raise AssertionError("non-interactive runs must not prompt")

    monkeypatch.setattr("builtins.input", _explode)

    assert navi_setup.main([]) == 0


def test_main_backs_up_the_previous_config_before_overwriting(
    fake_home, navi_installed, recorded_commands
):
    config = fake_home / ".config" / "navi" / "config.yaml"
    config.parent.mkdir(parents=True)
    config.write_text("original: true\n")

    navi_setup.main(["--force"])

    backups = list(config.parent.glob("config.yaml.bak.*"))
    assert len(backups) == 1
    assert backups[0].read_text() == "original: true\n"
