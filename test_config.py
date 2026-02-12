#!/usr/bin/env python3
"""Quick test script to validate the configuration system."""

import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent))

from gsdbot.config import Config, KernelConfig, AgentConfig


def test_default_config():
    """Test loading default configuration."""
    print("Testing default configuration...")
    config = Config.default()

    # Test kernel config
    assert isinstance(config.kernel_config, KernelConfig)
    assert config.kernel_config.log_level == "INFO"
    assert config.kernel_config.scheduler.max_concurrent_agents == 5
    assert config.kernel_config.audit.enabled is True
    print("✓ Kernel config loaded successfully")

    # Test agent config
    assert isinstance(config.agent_config, AgentConfig)
    assert config.agent_config.model.default_model == "claude-3-5-sonnet-20241022"
    assert config.agent_config.permissions.allow_bash is True
    assert config.agent_config.permissions.allow_filesystem_write is False
    print("✓ Agent config loaded successfully")

    # Test device config
    fs_config = config.get_device_config("filesystem")
    assert "working_directory" in fs_config
    print("✓ Device config accessible")

    # Test TUI config
    tui_config = config.get_tui_config()
    assert "theme" in tui_config
    print("✓ TUI config accessible")

    print("\n✅ All configuration tests passed!")


def test_config_validation():
    """Test configuration validation."""
    print("\nTesting configuration validation...")

    # Test invalid log level
    try:
        from gsdbot.config.kernel_config import KernelConfig

        kernel = KernelConfig(log_level="INVALID")
        assert False, "Should have raised ValueError"
    except ValueError as e:
        print(f"✓ Invalid log level caught: {e}")

    # Test invalid temperature
    try:
        from gsdbot.config.agent_config import AgentConfig, ModelConfig

        model = ModelConfig(temperature=3.0)
        agent = AgentConfig(model=model)
        assert False, "Should have raised ValueError"
    except ValueError as e:
        print(f"✓ Invalid temperature caught: {e}")

    print("✅ Validation tests passed!")


if __name__ == "__main__":
    test_default_config()
    test_config_validation()
