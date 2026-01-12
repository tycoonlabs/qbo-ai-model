"""Configuration loader utility for QBO Transaction Categorization project."""

import yaml
from pathlib import Path
from typing import Any, Dict


class Config:
    """Configuration loader and accessor."""

    def __init__(self, config_path: str = "config/config.yaml"):
        """Load configuration from YAML file.

        Args:
            config_path: Path to config YAML file relative to project root
        """
        # Find project root (where config/ directory exists)
        current = Path(__file__).resolve()
        for parent in [current] + list(current.parents):
            config_file = parent / config_path
            if config_file.exists():
                self.project_root = parent
                self.config_path = config_file
                break
        else:
            raise FileNotFoundError(f"Config file not found: {config_path}")

        # Load config
        with open(self.config_path, 'r') as f:
            self._config = yaml.safe_load(f)

    def __getitem__(self, key: str) -> Any:
        """Get config value by key."""
        return self._config[key]

    def get(self, key: str, default: Any = None) -> Any:
        """Get config value with default."""
        return self._config.get(key, default)

    def get_path(self, key: str) -> Path:
        """Get absolute path for a config key.

        Args:
            key: Dot-separated path to config value (e.g., 'data.processed_dir')

        Returns:
            Absolute path relative to project root
        """
        keys = key.split('.')
        value = self._config
        for k in keys:
            value = value[k]

        return self.project_root / value

    @property
    def project_name(self) -> str:
        return self._config['project']['name']

    @property
    def raw_data_path(self) -> Path:
        return self.project_root / self._config['data']['raw_data']

    @property
    def processed_dir(self) -> Path:
        return self.project_root / self._config['data']['processed_dir']

    @property
    def target_column(self) -> str:
        return self._config['target']['column_name']

    @property
    def random_state(self) -> int:
        return self._config['data']['random_state']

    def __repr__(self) -> str:
        return f"Config(project_root={self.project_root})"


# Singleton instance
_config = None


def get_config() -> Config:
    """Get or create global config instance."""
    global _config
    if _config is None:
        _config = Config()
    return _config


if __name__ == "__main__":
    # Test config loading
    config = get_config()
    print(f"Project: {config.project_name}")
    print(f"Project root: {config.project_root}")
    print(f"Raw data: {config.raw_data_path}")
    print(f"Target column: {config.target_column}")
    print(f"\nTarget categories goal: {config['target']['target_categories']}")
    print(f"Model baseline type: {config['model']['baseline']['type']}")
