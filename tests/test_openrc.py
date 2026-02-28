from typing import Any

import pytest

from decman.plugins import openrc as openrc_plugin


class FakeStore(dict):
    def ensure(self, key: str, default: Any) -> None:
        if key not in self:
            self[key] = default


class FakeModule:
    def __init__(self, name: str, services: set[str]) -> None:
        self.name = name
        self._changed = False
        self._services = services


def test_services_decorator_sets_attribute():
    @openrc_plugin.services
    def fn():
        pass

    assert getattr(fn, "__openrc__services__", False) is True


def test_process_modules_collects_services_and_marks_changed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plugin = openrc_plugin.OpenRC()
    store = FakeStore()
    mod1 = FakeModule("mod1", {"nginx", "crond"})
    mod2 = FakeModule("mod2", {"sshd"})

    def fake_run_methods(mod: FakeModule, attr: str) -> list[set[str]]:
        assert attr == "__openrc__services__"
        return [mod._services]

    monkeypatch.setattr(openrc_plugin.plugins, "run_methods_with_attribute", fake_run_methods)

    plugin.process_modules(store, [mod1, mod2])

    assert plugin.enabled_services == {"nginx", "crond", "sshd"}
    assert store["openrc_services_for_module"]["mod1"] == {"nginx", "crond"}
    assert store["openrc_services_for_module"]["mod2"] == {"sshd"}
    assert mod1._changed is True
    assert mod2._changed is True


def test_process_modules_does_not_mark_unchanged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plugin = openrc_plugin.OpenRC()
    store = FakeStore()
    store["openrc_services_for_module"] = {"mod1": {"sshd"}}
    mod1 = FakeModule("mod1", {"sshd"})

    def fake_run_methods(mod: FakeModule, attr: str) -> list[set[str]]:
        return [mod._services]

    monkeypatch.setattr(openrc_plugin.plugins, "run_methods_with_attribute", fake_run_methods)

    plugin.process_modules(store, [mod1])

    assert mod1._changed is False


def test_apply_enables_and_disables_services(monkeypatch: pytest.MonkeyPatch) -> None:
    plugin = openrc_plugin.OpenRC()
    store = FakeStore()

    plugin.enabled_services = {"nginx", "sshd"}
    store["openrc_services"] = {"crond", "sshd"}

    commands_run: list[list[str]] = []

    def fake_prg(cmd, **kwargs):
        commands_run.append(cmd)
        return ""

    monkeypatch.setattr(openrc_plugin.command, "prg", fake_prg)

    printed_lists: list[tuple[str, list[str]]] = []
    monkeypatch.setattr(
        openrc_plugin.output, "print_list",
        lambda title, items, **kw: printed_lists.append((title, items)),
    )

    ok = plugin.apply(store, dry_run=False)

    assert ok is True

    # nginx should be enabled (new), crond should be disabled (removed)
    enable_list = next(
        (items for title, items in printed_lists if "Enabling" in title), None
    )
    assert enable_list == ["nginx"]

    disable_list = next(
        (items for title, items in printed_lists if "Disabling" in title), None
    )
    assert disable_list == ["crond"]

    # Verify rc-update commands were run
    assert ["rc-update", "add", "nginx", "default"] in commands_run
    assert ["rc-update", "del", "crond", "default"] in commands_run

    # Store updated
    assert store["openrc_services"] == {"nginx", "sshd"}


def test_apply_dry_run_does_not_mutate(monkeypatch: pytest.MonkeyPatch) -> None:
    plugin = openrc_plugin.OpenRC()
    store = FakeStore()

    plugin.enabled_services = {"nginx"}
    store["openrc_services"] = {"crond"}

    commands_run: list[list[str]] = []

    def fake_prg(cmd, **kwargs):
        commands_run.append(cmd)
        return ""

    monkeypatch.setattr(openrc_plugin.command, "prg", fake_prg)
    monkeypatch.setattr(openrc_plugin.output, "print_list", lambda *a, **kw: None)

    ok = plugin.apply(store, dry_run=True)

    assert ok is True
    assert commands_run == []
    assert store["openrc_services"] == {"crond"}  # unchanged


def test_apply_returns_false_on_command_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    plugin = openrc_plugin.OpenRC()
    store = FakeStore()

    plugin.enabled_services = {"nginx"}
    store["openrc_services"] = set()

    def fake_prg(cmd, **kwargs):
        raise openrc_plugin.errors.CommandFailedError(cmd, 1, "rc-update failed")

    monkeypatch.setattr(openrc_plugin.command, "prg", fake_prg)
    monkeypatch.setattr(openrc_plugin.output, "print_list", lambda *a, **kw: None)
    monkeypatch.setattr(openrc_plugin.output, "print_error", lambda msg: None)
    monkeypatch.setattr(openrc_plugin.output, "print_traceback", lambda: None)
    monkeypatch.setattr(openrc_plugin.output, "print_command_output", lambda msg: None)

    ok = plugin.apply(store, dry_run=False)

    assert ok is False


def test_commands_builder() -> None:
    cmds = openrc_plugin.OpenRCCommands()

    assert cmds.add_service("nginx") == ["rc-update", "add", "nginx", "default"]
    assert cmds.del_service("nginx") == ["rc-update", "del", "nginx", "default"]
    assert cmds.add_service("sshd", "boot") == ["rc-update", "add", "sshd", "boot"]
    assert cmds.del_service("sshd", "boot") == ["rc-update", "del", "sshd", "boot"]
