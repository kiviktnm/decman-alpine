import shutil

import decman.config as config
import decman.core.command as command
import decman.core.error as errors
import decman.core.module as module
import decman.core.output as output
import decman.core.store as _store
import decman.plugins as plugins

DEFAULT_RUNLEVEL = "default"


def services(fn):
    """
    Annotate that this function returns a set of OpenRC service names that should be enabled.

    Services are enabled in the ``default`` runlevel.

    Return type of ``fn``: ``set[str]``
    """
    fn.__openrc__services__ = True
    return fn


class OpenRC(plugins.Plugin):
    """
    Plugin that manages OpenRC services on Alpine Linux.

    Services are enabled/disabled in the ``default`` runlevel via ``rc-update``.
    Uses store-based diffing to determine which services to enable or disable.
    """

    NAME = "openrc"

    def __init__(self) -> None:
        self.enabled_services: set[str] = set()
        self.commands = OpenRCCommands()

    def available(self) -> bool:
        return shutil.which("rc-update") is not None

    def process_modules(self, store: _store.Store, modules: list[module.Module]):
        store.ensure("openrc_services_for_module", {})

        for mod in modules:
            store["openrc_services_for_module"].setdefault(mod.name, set())

            mod_services = set().union(
                *plugins.run_methods_with_attribute(mod, "__openrc__services__")
            )

            if store["openrc_services_for_module"][mod.name] != mod_services:
                mod._changed = True
                output.print_debug(
                    f"Module '{mod.name}' set to changed due to modified openrc services."
                )

            self.enabled_services |= mod_services

            store["openrc_services_for_module"][mod.name] = mod_services

    def apply(
        self, store: _store.Store, dry_run: bool = False, params: list[str] | None = None
    ) -> bool:
        store.ensure("openrc_services", set())

        to_enable = self.enabled_services - store["openrc_services"]
        to_disable = store["openrc_services"] - self.enabled_services

        try:
            if to_enable:
                output.print_list("Enabling OpenRC services:", sorted(to_enable))
                if not dry_run:
                    for service in sorted(to_enable):
                        cmd = self.commands.add_service(service)
                        command.prg(cmd, pty=config.debug_output)
                    store["openrc_services"] |= to_enable

            if to_disable:
                output.print_list("Disabling OpenRC services:", sorted(to_disable))
                if not dry_run:
                    for service in sorted(to_disable):
                        cmd = self.commands.del_service(service)
                        command.prg(cmd, pty=config.debug_output, check=False)
                    store["openrc_services"] -= to_disable

        except errors.CommandFailedError as error:
            output.print_error("Running an OpenRC command failed.")
            output.print_error(str(error))
            if error.output:
                output.print_command_output(error.output)
            output.print_traceback()
            return False
        return True


class OpenRCCommands:
    """
    Command builders for OpenRC service management. Separated for testability.
    """

    def add_service(self, service: str, runlevel: str = DEFAULT_RUNLEVEL) -> list[str]:
        """
        Running this command enables the given service in the specified runlevel.
        """
        return ["rc-update", "add", service, runlevel]

    def del_service(self, service: str, runlevel: str = DEFAULT_RUNLEVEL) -> list[str]:
        """
        Running this command disables the given service in the specified runlevel.
        """
        return ["rc-update", "del", service, runlevel]
