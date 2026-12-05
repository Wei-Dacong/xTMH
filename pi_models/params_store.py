"""Helpers for loading and saving best_params.

When para_search finishes it writes the best parameters for the current config
to best_params.json; kfold reads them back by config signature and overrides
its defaults.
"""

import json
import os

DEFAULT_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "best_params.json"
)


def config_signature(config):
    """Encode config as a unique key, e.g. 'orbmol|direct|false'."""
    return (
        f"{config['base_method']}|{config.get('mode', 'direct')}|"
        f"{str(config.get('use_base_energy', False)).lower()}"
    )


def load_all(path=None):
    path = path or DEFAULT_PATH
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def load_best_params(model, config, path=None):
    """Return the best params for the given model and config (empty dict if none)."""
    return load_all(path).get(model, {}).get(config_signature(config), {})


def save_best_params(model, config, params, path=None):
    """Write the best params under the model + config signature in the JSON file."""
    path = path or DEFAULT_PATH
    data = load_all(path)
    data.setdefault(model, {})[config_signature(config)] = params
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
