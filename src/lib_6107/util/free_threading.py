# ------------------------------------------------------------------------ #
#      o-o      o                o                                         #
#     /         |                |                                         #
#    O     o  o O-o  o-o o-o     |  oo o--o o-o o-o                        #
#     \    |  | |  | |-' |   \   o | | |  |  /   /                         #
#      o-o o--O o-o  o-o o    o-o  o-o-o--O o-o o-o                        #
#             |                           |                                #
#          o--o                        o--o                                #
#                        o--o      o         o                             #
#                        |   |     |         |  o                          #
#                        O-Oo  o-o O-o  o-o -o-    o-o o-o                 #
#                        |  \  | | |  | | |  |  | |     \                  #
#                        o   o o-o o-o  o-o  o  |  o-o o-o                 #
#                                                                          #
#    Jemison High School - Huntsville Alabama                              #
# ------------------------------------------------------------------------ #
"""
Utility to detect if free-threading is available and if not, why.
"""

import importlib
import pkgutil
import subprocess  # nosec B404
import sys
import sysconfig


def discover_modules(skip_private_models: bool, recursive: bool) -> list[str]:
    """Discover top-level modules or recursively walk all submodules."""
    discovered = set(sys.builtin_module_names)

    # Skip noisy or side-effect-heavy standard library packages during recursive walks
    skip_prefixes = ("test", "idlelib", "tkinter", "turtledemo", "ensurepip", "venv")

    if not recursive:
        for mod_info in pkgutil.iter_modules():
            # Skip private/internal modules if desired, or keep all
            if not skip_private_models or not mod_info.name.startswith("_"):
                discovered.add(mod_info.name)
    else:
        # walk_packages imports parent packages to inspect their __path__.
        # Use onerror to safely ignore packages that fail to import during discovery.
        def handle_walk_error(name: str) -> None:
            pass

        # Filter top-level paths first so we don't walk excluded stdlib test suites
        top_level = [
            m
            for m in pkgutil.iter_modules()
            if (not skip_private_models or not m.name.startswith("_")) and not m.name.startswith(skip_prefixes)
        ]

        for mod_info in top_level:
            discovered.add(mod_info.name)
            if mod_info.ispkg:
                try:
                    pkg = importlib.import_module(mod_info.name)
                    pkg_path = getattr(pkg, "__path__", None)
                    if pkg_path:
                        for sub_info in pkgutil.walk_packages(
                            pkg_path, prefix=f"{mod_info.name}.", onerror=handle_walk_error
                        ):
                            # Skip private submodules (e.g. pkg._internal) unless you want them audited
                            parts = sub_info.name.split(".")
                            if not any(part.startswith("_") for part in parts):
                                discovered.add(sub_info.name)
                except Exception:
                    # Import failures are expected during discovery; the subprocess audit below
                    # records them as import errors instead of crashing here.
                    pass  # nosec B110

    return sorted(discovered)


def is_free_threading(skip_private_models: bool = False, recursive: bool = False) -> tuple[bool, str]:
    """
    The approach:

    • No Python-level reflection for C slots. In the Python C-API, extensions opt into
      free-threading via the Py_mod_gil slot (Py_MOD_GIL_NOT_USED) or
      PyUnstable_Module_SetGIL() during C initialization. That metadata isn't exposed
      as a Python attribute on the resulting module object.

    • Subprocess isolation in the loop. Because re-enabling the GIL is irreversible
      for the rest of a process's lifetime, testing sys.modules in a quick subprocess
      per module lets you inspect every module cleanly without the first incompatible
      module masking the rest. (Note: if you launch the parent script with -X gil=0,
      sys.executable won't automatically inherit -X gil=0, ensuring the subprocess
      accurately triggers the RuntimeWarning when an extension lacks Py_MOD_GIL_NOT_USED.)

    • Pure Python vs. C extensions. Pure Python modules automatically support
      free-threading and never trigger the GIL; only compiled extensions (C, C++, Cython,
      Rust/PyO3) without the compatibility marker will fail the check.

    :return: true if free-threading is available, false otherwise. If false, first
            reason it is not supported is returned
    """
    # 1. Verify we are on a free-threaded build and check live GIL status
    is_ft_build = sysconfig.get_config_var("Py_GIL_DISABLED")

    print(f"Python version:      {sys.version.splitlines()[0]}")
    print(f"Free-threaded build: {is_ft_build}")

    if is_ft_build is None:
        return False, "Not a free-threaded build of Python"

    if not bool(is_ft_build):
        return False, "Py_GIL_DISABLED is 'false'"

    try:
        gil_enabled = sys._is_gil_enabled()
        print(f"Initial GIL enabled: {gil_enabled}")

    except Exception:
        return False, "Python binary does not have free-threading support"

    if gil_enabled:
        return True, ""

    # 2. Dynamically discover top-level modules via introspection
    # Combine compiled built-ins with discoverable modules in sys.path
    modules_to_scan = discover_modules(skip_private_models, recursive)

    print("Auditing modules for explicit free-threading support...")
    unsupported = []
    import_errors = []

    # 3. Loop through discovered modules to test compatibility
    for mod_name in modules_to_scan:
        # Run each import in an isolated subprocess so a single incompatible C extension
        # doesn't re-enable the GIL for the rest of the loop
        check_code = (
            "import sys, warnings; "
            "warnings.simplefilter('error', RuntimeWarning); "
            f"__import__({mod_name!r}); "
            "sys.exit(1 if sys._is_gil_enabled() else 0)"
        )
        # sys.executable is trusted; mod_name/check_code come from local module discovery, not
        # untrusted input. shell=False (the default) is intentional.
        result = subprocess.run([sys.executable, "-c", check_code], capture_output=True, text=True)  # nosec B603
        if result.returncode != 0:
            stderr_lines = result.stderr.strip().splitlines()
            reason = stderr_lines[-1] if stderr_lines else "Unknown error"

            # Distinguish between modules that triggered the GIL vs. modules that failed to import
            if "global interpreter lock" in result.stderr or "RuntimeWarning" in result.stderr:
                unsupported.append((mod_name, reason))
            else:
                import_errors.append((mod_name, reason))

    if not unsupported and not import_errors:
        return False, "GIL is enabled but found no unsupported modules or incurred no import errors"

    unsupported_msg = f"Unsupported modules: {unsupported}"
    import_msg = f"Import errors: {import_errors}"

    return False, unsupported_msg + ", " + import_msg
