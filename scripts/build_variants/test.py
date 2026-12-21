"""Build variant: test. The test-only half of ``production.py``; read it first.

For local stacks and the test harnesses, where the registry runs with ``can_test_mode`` and the test sign-in
flags. Never deploy it to an environment that serves the public: ``get_env_config`` and ``/version`` report
``build_variant``, and the wasm holds the marker below, which the packer refuses to find in a production build.
"""

BUILD_VARIANT = "test"

# Literals, so the packer can find them in the wasm's embedded sources.
TEST_BUILD_MARKER = "GAAS_REGISTRY_TEST_BUILD"
# Mainnet: test flags stay refused there, as they were before the registry had two builds.
REGISTRY_MAINNET_NETWORKS = ("ic",)


def honours_test_settings():
    """Whether stored test flags and ``can_test_mode`` count: yes, in this build."""
    return True


def test_flags_allowed(network):
    """Whether a test flag may be turned on, on ``network``: anywhere but mainnet."""
    return (network or "").strip().lower() not in REGISTRY_MAINNET_NETWORKS
