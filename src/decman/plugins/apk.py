import shutil

import decman.core.command as command
import decman.core.error as errors
import decman.core.module as module
import decman.core.output as output
import decman.core.store as _store
import decman.plugins as plugins

WORLD_FILE = "/etc/apk/world"


def packages(fn):
    """
    Annotate that this function returns a set of apk package names that should be installed.

    Return type of ``fn``: ``set[str]``
    """
    fn.__apk__packages__ = True
    return fn


class Apk(plugins.Plugin):
    """
    Plugin that manages packages on Alpine Linux via ``apk``.

    Manages all explicitly installed packages (the "world" file). Packages not declared
    by decman are removed. Dependencies are handled automatically by apk.
    """

    NAME = "apk"

    def __init__(self) -> None:
        self.packages: set[str] = set()
        self.commands = ApkCommands()

    def available(self) -> bool:
        return shutil.which("apk") is not None

    def process_modules(self, store: _store.Store, modules: list[module.Module]):
        store.ensure("apk_packages_for_module", {})

        for mod in modules:
            store["apk_packages_for_module"].setdefault(mod.name, set())

            mod_packages = set().union(
                *plugins.run_methods_with_attribute(mod, "__apk__packages__")
            )

            if store["apk_packages_for_module"][mod.name] != mod_packages:
                mod._changed = True
                output.print_debug(
                    f"Module '{mod.name}' set to changed due to modified apk packages."
                )

            self.packages |= mod_packages

            store["apk_packages_for_module"][mod.name] = mod_packages

    def apply(
        self, store: _store.Store, dry_run: bool = False, params: list[str] | None = None
    ) -> bool:
        try:
            interface = ApkInterface(self.commands)

            world = interface.get_world()

            to_install = self.packages - world
            to_remove = world - self.packages

            output.print_summary("Upgrading packages.")
            if not dry_run:
                interface.upgrade()

            if to_install:
                output.print_list("Installing apk packages:", sorted(to_install))
                if not dry_run:
                    interface.install(to_install)

            if to_remove:
                output.print_list("Removing apk packages:", sorted(to_remove))
                if not dry_run:
                    interface.remove(to_remove)

        except errors.CommandFailedError as error:
            output.print_error(
                "apk command exited with an unexpected return code. "
                "You may have cancelled an operation."
            )
            output.print_error(str(error))
            if error.output:
                output.print_command_output(error.output)
            output.print_traceback()
            return False
        return True


class ApkCommands:
    """
    Command builders for Alpine package management. Separated for testability.
    """

    def install(self, pkgs: set[str]) -> list[str]:
        """
        Running this command installs the given packages.
        """
        return ["apk", "add"] + sorted(pkgs)

    def remove(self, pkgs: set[str]) -> list[str]:
        """
        Running this command removes the given packages.
        """
        return ["apk", "del"] + sorted(pkgs)

    def upgrade(self) -> list[str]:
        """
        Running this command upgrades all installed packages.
        """
        return ["apk", "upgrade"]


class ApkInterface:
    """
    High-level interface for running apk commands.

    On failure, methods raise ``CommandFailedError``.
    """

    def __init__(self, commands: ApkCommands) -> None:
        self._commands = commands

    def get_world(self) -> set[str]:
        """
        Returns the set of explicitly installed packages by reading the world file.
        """
        try:
            with open(WORLD_FILE) as f:
                return {line.strip() for line in f if line.strip()}
        except FileNotFoundError:
            return set()

    def install(self, packages: set[str]):
        """
        Installs the given packages via apk add.
        """
        if not packages:
            return

        cmd = self._commands.install(packages)
        command.prg(cmd)

    def remove(self, packages: set[str]):
        """
        Removes the given packages via apk del.
        """
        if not packages:
            return

        cmd = self._commands.remove(packages)
        command.prg(cmd)

    def upgrade(self):
        """
        Upgrades all installed packages.
        """
        cmd = self._commands.upgrade()
        command.prg(cmd)
