"""Tests for the Config class."""

import pytest

from common_grants_sdk.client.config import Config


class TestConfig:
    """Tests for the Config class."""

    def test_required_base_url(self, monkeypatch):
        """Test that base_url is required."""
        # Clear any existing env vars
        monkeypatch.delenv("CG_API_BASE_URL", raising=False)
        monkeypatch.delenv("CG_API_KEY", raising=False)
        with pytest.raises(ValueError, match="base_url is required"):
            Config()

    def test_override_base_url(self):
        """Test overriding base URL."""
        config = Config(base_url="https://api.example.com", api_key="test-key")
        assert config.base_url == "https://api.example.com"

    def test_override_api_key(self):
        """Test overriding API key."""
        config = Config(base_url="https://api.example.com", api_key="custom-key")
        assert config.api_key == "custom-key"

    def test_override_timeout(self):
        """Test overriding timeout."""
        config = Config(
            base_url="https://api.example.com", api_key="test-key", timeout=30.0
        )
        assert config.timeout == 30.0

    def test_override_page_size(self):
        """Test overriding page size."""
        config = Config(
            base_url="https://api.example.com", api_key="test-key", page_size=50
        )
        assert config.page_size == 50

    def test_default_timeout(self):
        """Test default timeout value."""
        config = Config(base_url="https://api.example.com", api_key="test-key")
        assert config.timeout == Config.DEFAULT_TIMEOUT

    def test_default_page_size(self):
        """Test default page size value."""
        config = Config(base_url="https://api.example.com", api_key="test-key")
        assert config.page_size == Config.DEFAULT_PAGE_SIZE

    def test_environment_variable_base_url(self, monkeypatch):
        """Test loading base URL from environment variable."""
        monkeypatch.setenv("CG_API_BASE_URL", "https://env-api.example.com")
        config = Config(api_key="test-key")
        assert config.base_url == "https://env-api.example.com"

    def test_environment_variable_api_key(self, monkeypatch):
        """Test loading API key from environment variable."""
        monkeypatch.setenv("CG_API_KEY", "env-api-key")
        config = Config(base_url="https://api.example.com")
        assert config.api_key == "env-api-key"

    def test_environment_variable_timeout(self, monkeypatch):
        """Test loading timeout from environment variable."""
        monkeypatch.setenv("CG_API_TIMEOUT", "20")
        config = Config(base_url="https://api.example.com", api_key="test-key")
        assert config.timeout == 20.0

    def test_environment_variable_page_size(self, monkeypatch):
        """Test loading page size from environment variable."""
        monkeypatch.setenv("CG_API_PAGE_SIZE", "50")
        config = Config(base_url="https://api.example.com", api_key="test-key")
        assert config.page_size == 50

    def test_parameter_overrides_env_var(self, monkeypatch):
        """Test that parameters override environment variables."""
        monkeypatch.setenv("CG_API_BASE_URL", "https://env.example.com")
        config = Config(base_url="https://param.example.com", api_key="test-key")
        assert config.base_url == "https://param.example.com"

    def test_invalid_url_no_protocol(self):
        """Test that invalid URLs raise ValueError."""
        with pytest.raises(ValueError, match="must start with http:// or https://"):
            Config(base_url="invalid-url", api_key="test-key")

    def test_invalid_url_empty_string(self, monkeypatch):
        """Test that empty URL raises ValueError."""
        monkeypatch.delenv("CG_API_BASE_URL", raising=False)
        with pytest.raises(ValueError, match="base_url is required"):
            Config(base_url="", api_key="test-key")

    def test_http_url_valid(self):
        """Test that http:// URLs are valid."""
        config = Config(base_url="http://localhost:8080", api_key="test-key")
        assert config.base_url == "http://localhost:8080"

    def test_https_url_valid(self):
        """Test that https:// URLs are valid."""
        config = Config(base_url="https://api.example.com", api_key="test-key")
        assert config.base_url == "https://api.example.com"


class TestConfigVersion:
    """Tests for the Config version setting."""

    def test_version_from_argument(self, monkeypatch):
        """Test that version can be set from the constructor argument."""
        monkeypatch.delenv("CG_API_VERSION", raising=False)
        config = Config(
            base_url="https://api.example.com", api_key="test-key", version="0.6.0"
        )
        assert config.version == "0.6.0"

    def test_version_from_environment_variable(self, monkeypatch):
        """Test loading version from the CG_API_VERSION environment variable."""
        monkeypatch.setenv("CG_API_VERSION", "0.5.0")
        config = Config(base_url="https://api.example.com", api_key="test-key")
        assert config.version == "0.5.0"

    def test_version_argument_overrides_env_var(self, monkeypatch):
        """Test that the version argument beats CG_API_VERSION."""
        monkeypatch.setenv("CG_API_VERSION", "0.5.0")
        config = Config(
            base_url="https://api.example.com", api_key="test-key", version="0.6.0"
        )
        assert config.version == "0.6.0"

    def test_version_defaults_to_none(self, monkeypatch):
        """Test that version is None when neither argument nor env var is set."""
        monkeypatch.delenv("CG_API_VERSION", raising=False)
        config = Config(base_url="https://api.example.com", api_key="test-key")
        assert config.version is None

    @pytest.mark.parametrize("bad_version", ["v0.6.0", "0.6", "01.2.3", "latest"])
    def test_invalid_version_argument_raises(self, monkeypatch, bad_version):
        """Test that an invalid version argument raises ValueError."""
        monkeypatch.delenv("CG_API_VERSION", raising=False)
        with pytest.raises(ValueError, match=bad_version):
            Config(
                base_url="https://api.example.com",
                api_key="test-key",
                version=bad_version,
            )

    def test_invalid_version_env_var_raises(self, monkeypatch):
        """Test that an invalid CG_API_VERSION raises ValueError."""
        monkeypatch.setenv("CG_API_VERSION", "v0.5.0")
        with pytest.raises(ValueError, match="v0.5.0"):
            Config(base_url="https://api.example.com", api_key="test-key")


class TestOptionalApiKey:
    """api_key is optional so discovery and public APIs work without credentials."""

    def test_api_key_defaults_to_none(self, monkeypatch):
        """Without api_key or CG_API_KEY, Config builds with no key."""
        monkeypatch.delenv("CG_API_KEY", raising=False)
        config = Config(base_url="https://api.example.com")
        assert config.api_key is None

    def test_empty_api_key_is_none(self, monkeypatch):
        """An empty CG_API_KEY counts as no key."""
        monkeypatch.setenv("CG_API_KEY", "")
        assert Config(base_url="https://api.example.com").api_key is None


class TestVersionPolicyOptions:
    """Tests for unconfirmed_version and on_version_lifecycle."""

    def test_defaults_are_none(self):
        """Both options default to None (version-dependent / default logging)."""
        config = Config(base_url="https://api.example.com")
        assert config.unconfirmed_version is None
        assert config.on_version_lifecycle is None

    @pytest.mark.parametrize("policy", ["error", "warn", "allow"])
    def test_accepts_each_policy(self, policy):
        """Each documented policy is accepted."""
        config = Config(base_url="https://api.example.com", unconfirmed_version=policy)
        assert config.unconfirmed_version == policy

    def test_rejects_an_unknown_policy(self):
        """An unknown policy raises ValueError naming the option."""
        with pytest.raises(ValueError, match="unconfirmed_version"):
            Config(base_url="https://api.example.com", unconfirmed_version="sometimes")  # type: ignore[arg-type]

    @pytest.mark.parametrize("handler", [True, 0, 0.0])
    def test_rejects_a_non_callable_lifecycle_handler(self, handler):
        """on_version_lifecycle must be a callable, None or False."""
        with pytest.raises(ValueError, match="on_version_lifecycle"):
            Config(base_url="https://api.example.com", on_version_lifecycle=handler)

    def test_copy_keeps_the_options(self):
        """copy.copy (used by VersionedClient) keeps both options."""
        import copy

        def handler(event):
            return None

        config = Config(
            base_url="https://api.example.com",
            unconfirmed_version="allow",
            on_version_lifecycle=handler,
        )
        copied = copy.copy(config)
        assert copied.unconfirmed_version == "allow"
        assert copied.on_version_lifecycle is handler
