from typing import Any

import pytest

from decman.plugins import apk as apk_plugin


class FakeStore(dict):
    def ensure(self, key: str, default: Any) -> None:
        if key not in self:
            self[key] = default


class FakeModule:
    def __init__(self, name: str, packages: set[str]) -> None:
        self.name = name
        self._changed = False
        self._packages = packages


def test_packages_decorator_sets_attribute():
    @apk_plugin.packages
    def fn():
        pass

    assert getattr(fn, "__apk__packages__", False) is True


def test_process_modules_collects_packages_and_marks_changed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plugin = apk_plugin.Apk()
    store = FakeStore()
    mod1 = FakeModule("mod1", {"curl", "git"})
    mod2 = FakeModule("mod2", {"nginx"})

    def fake_run_methods(mod: FakeModule, attr: str) -> list[set[str]]:
        assert attr == "__apk__packages__"
        return [mod._packages]

    monkeypatch.setattr(apk_plugin.plugins, "run_methods_with_attribute", fake_run_methods)

    plugin.process_modules(store, [mod1, mod2])

    assert plugin.packages == {"curl", "git", "nginx"}
    assert store["apk_packages_for_module"]["mod1"] == {"curl", "git"}
    assert store["apk_packages_for_module"]["mod2"] == {"nginx"}
    assert mod1._changed is True
    assert mod2._changed is True


def test_process_modules_does_not_mark_unchanged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plugin = apk_plugin.Apk()
    store = FakeStore()
    store["apk_packages_for_module"] = {"mod1": {"curl"}}
    mod1 = FakeModule("mod1", {"curl"})

    def fake_run_methods(mod: FakeModule, attr: str) -> list[set[str]]:
        return [mod._packages]

    monkeypatch.setattr(apk_plugin.plugins, "run_methods_with_attribute", fake_run_methods)

    plugin.process_modules(store, [mod1])

    assert mod1._changed is False


def test_apply_dry_run_computes_sets_correctly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plugin = apk_plugin.Apk()
    store = FakeStore()

    plugin.packages = {"keep", "new-pkg"}

    class FakeInterface:
        def __init__(self, commands) -> None:
            self.install_called_with: set[str] | None = None
            self.remove_called_with: set[str] | None = None
            self.upgrade_called = False

        def get_world(self) -> set[str]:
            return {"keep", "old-pkg"}

        def install(self, pkgs: set[str]) -> None:
            self.install_called_with = pkgs

        def remove(self, pkgs: set[str]) -> None:
            self.remove_called_with = pkgs

        def upgrade(self) -> None:
            self.upgrade_called = True

    fake_iface = FakeInterface(None)

    monkeypatch.setattr(apk_plugin, "ApkInterface", lambda commands: fake_iface)

    printed_lists: list[tuple[str, list[str]]] = []
    printed_summaries: list[str] = []

    monkeypatch.setattr(
        apk_plugin.output, "print_list",
        lambda title, items, **kw: printed_lists.append((title, items)),
    )
    monkeypatch.setattr(
        apk_plugin.output, "print_summary", lambda msg: printed_summaries.append(msg),
    )

    ok = plugin.apply(store, dry_run=True)

    assert ok is True

    install_list = next(
        (items for title, items in printed_lists if "Installing" in title), None
    )
    assert install_list == ["new-pkg"]

    remove_list = next(
        (items for title, items in printed_lists if "Removing" in title), None
    )
    assert remove_list == ["old-pkg"]

    # No mutating calls in dry-run
    assert fake_iface.install_called_with is None
    assert fake_iface.remove_called_with is None
    assert fake_iface.upgrade_called is False


def test_apply_removes_undeclared_world_packages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """All world packages not declared by decman should be removed."""
    plugin = apk_plugin.Apk()
    store = FakeStore()

    plugin.packages = {"nginx"}

    class FakeInterface:
        def __init__(self, commands) -> None:
            self.removed: set[str] | None = None

        def get_world(self) -> set[str]:
            return {"nginx", "stray-pkg", "another-stray"}

        def install(self, pkgs: set[str]) -> None:
            pass

        def remove(self, pkgs: set[str]) -> None:
            self.removed = pkgs

        def upgrade(self) -> None:
            pass

    fake_iface = FakeInterface(None)
    monkeypatch.setattr(apk_plugin, "ApkInterface", lambda commands: fake_iface)
    monkeypatch.setattr(apk_plugin.output, "print_list", lambda *a, **kw: None)
    monkeypatch.setattr(apk_plugin.output, "print_summary", lambda *a, **kw: None)

    ok = plugin.apply(store, dry_run=False)

    assert ok is True
    assert fake_iface.removed == {"stray-pkg", "another-stray"}


def test_apply_returns_false_on_command_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plugin = apk_plugin.Apk()
    store = FakeStore()
    plugin.packages = set()

    class FailingInterface:
        def __init__(self, commands) -> None:
            pass

        def get_world(self) -> set[str]:
            raise apk_plugin.errors.CommandFailedError(["apk", "upgrade"], 1, "upgrade failed")

    monkeypatch.setattr(apk_plugin, "ApkInterface", FailingInterface)

    errors_logged: list[str] = []
    monkeypatch.setattr(apk_plugin.output, "print_error", lambda msg: errors_logged.append(msg))
    monkeypatch.setattr(apk_plugin.output, "print_traceback", lambda: None)
    monkeypatch.setattr(apk_plugin.output, "print_command_output", lambda msg: None)

    ok = plugin.apply(store, dry_run=False)

    assert ok is False
    assert any("apk" in msg for msg in errors_logged)


def test_commands_builder() -> None:
    cmds = apk_plugin.ApkCommands()

    assert cmds.install({"b", "a"}) == ["apk", "add", "a", "b"]
    assert cmds.remove({"b", "a"}) == ["apk", "del", "a", "b"]
    assert cmds.upgrade() == ["apk", "upgrade"]


def test_get_world_reads_file(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    world_file = tmp_path / "world"
    world_file.write_text("nginx\ncurl\n\ngit\n")

    monkeypatch.setattr(apk_plugin, "WORLD_FILE", str(world_file))

    iface = apk_plugin.ApkInterface(apk_plugin.ApkCommands())
    result = iface.get_world()

    assert result == {"nginx", "curl", "git"}


def test_get_world_missing_file_returns_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(apk_plugin, "WORLD_FILE", "/nonexistent/path/world")

    iface = apk_plugin.ApkInterface(apk_plugin.ApkCommands())
    result = iface.get_world()

    assert result == set()
