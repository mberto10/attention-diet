"""Small helpers every script shares: errors, JSON files, fingerprints and the plugin's folders."""
import hashlib
import json
import os
from pathlib import Path
import ssl
import tempfile

PLUGIN = Path(__file__).resolve().parents[1]


def tls_context():
    """certifi's CA bundle when installed: python.org builds on macOS ship without system roots."""
    try:
        import certifi
    except ImportError:
        return ssl.create_default_context()
    return ssl.create_default_context(cafile=certifi.where())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def read_json(path):
    return json.loads(Path(path).expanduser().read_text())


def digest(document):
    """The one canonical JSON fingerprint for contracts and proposals."""
    return hashlib.sha256(json.dumps(document, sort_keys=True, ensure_ascii=False,
                                     separators=(',', ':')).encode()).hexdigest()


def home():
    """Where contracts, views, runs, user source adapters and the key file live."""
    override = os.environ.get('ATTENTION_DIET_HOME')
    if override:
        return Path(override).expanduser()
    return Path(os.environ.get('XDG_CONFIG_HOME') or '~/.config').expanduser() / 'attention-diet'


def state_home():
    """Where run folders and imported lists live."""
    override = os.environ.get('ATTENTION_DIET_STATE')
    if override:
        return Path(override).expanduser()
    return Path(os.environ.get('XDG_STATE_HOME') or '~/.local/state').expanduser() / 'attention-diet'


def write_private(path, text):
    """Atomic write, readable by the user only."""
    path = Path(path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporary = tempfile.mkstemp(prefix='.pending-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream:
            stream.write(text)
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def write_json(path, document):
    write_private(path, json.dumps(document, ensure_ascii=False, indent=2) + '\n')
