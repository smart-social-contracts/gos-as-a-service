"""Build variant: production. Source of truth for ``src/realm_registry_backend/core/build_variant.py``.

``scripts/pack_registry_backend.py`` copies one variant of this directory over that module before packing, so
the variant that was not chosen is absent from the wasm. Production is the checked-in default. The registry's
test paths stay in the wasm, but each asks this module first, and its answers are constants: a test flag or a
``can_test_mode`` row left in the registry's storage finds nothing to switch on.

What production turns off: test flags (``test_mode``, ``ii_bypass``, ``user_self_registration``, …) and
``can_test_mode``, which skips the credit checks and lets the realms this registry installs take test settings.
The two ordinary flags, ``disable_card_billing`` and ``assistant_experimental_notice``, are no test settings and
work in both builds.
"""

BUILD_VARIANT = "production"


def honours_test_settings():
    """Whether stored test flags and ``can_test_mode`` count for anything: never, in this build."""
    return False


def test_flags_allowed(network):
    """Whether a test flag may be turned on, on ``network``: never, in this build."""
    return False
