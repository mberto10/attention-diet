"""Small helpers every script shares: errors, JSON files, fingerprints and the plugin's folders."""
import hashlib
from http.client import HTTPException
import ipaddress
import json
import os
from pathlib import Path
import socket
import ssl
import sys
import tempfile
import time
import urllib.error
from urllib.parse import urlsplit, urlunsplit

if sys.platform == 'win32':  # file locks, private file modes and signals here are those of macOS and Linux
    sys.exit('Attention Diet runs on macOS and Linux. On Windows, install and run it inside WSL: https://learn.microsoft.com/windows/wsl/install')

PLUGIN = Path(__file__).resolve().parents[1]
LOCAL_HOST_SUFFIXES = ('.localhost', '.local', '.localdomain', '.internal', '.home.arpa')
RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504, 529}  # answers that say "not now", not "never"
RETRY_PAUSE_SECONDS = 3
sleep = time.sleep  # replaced in tests


def refused_for_now(error):
    """The server said "not now", or the request never got out. A paid call can be asked again: it did not run.
    A connection that drops while the answer is read is not this: the call may have run."""
    if isinstance(error, urllib.error.HTTPError):
        return error.code in RETRY_STATUS
    return isinstance(error, urllib.error.URLError)


def passes(error):
    """A failure worth a second try: `refused_for_now`, or no answer in time."""
    return refused_for_now(error) or isinstance(error, (TimeoutError, socket.timeout, ConnectionError))


def whole(call):
    """`call()`, where an answer cut off or garbled on the way is a ConnectionError like any other lost connection."""
    try:
        return call()
    except HTTPException as error:
        if isinstance(error, OSError):
            raise
        raise ConnectionError(f'The connection broke off before the answer was complete ({type(error).__name__})') from None


def again(call, retries=1, passing=passes, pause=RETRY_PAUSE_SECONDS):
    """`call()`, tried again after a growing pause while its failure is one that passes. Every source reads through it."""
    for attempt in range(retries + 1):
        try:
            return whole(call)
        except Exception as error:  # noqa: BLE001 - `passing` decides; everything else is raised as it came
            if attempt == retries or not passing(error):
                raise
            sleep(pause * (attempt + 1))


def _parse_ip(host):
    """Parse standard IPv4/IPv6 as well as shorthand, octal or hex IPv4 forms."""
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        pass
    try:
        return ipaddress.IPv4Address(socket.inet_aton(host))
    except OSError:
        return None


def validate_public_https(value, allow_invalid=False):
    """Ensure value is a plain public https:// URL without credentials, whitespace or private hosts."""
    require(isinstance(value, str) and bool(value), 'Public feed URL must be a non-empty string')
    require(not any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in value),
            f'Public feed URL must not contain whitespace or control characters: {value}')
    parts = urlsplit(value)
    require(parts.scheme.lower() == 'https' and bool(parts.hostname),
            f'Public feed URL must be an https:// address: {value}')
    require(parts.username is None and parts.password is None,
            'Public feed URL must not include credentials')
    try:
        _ = parts.port
    except ValueError:
        raise ValueError(f'Public feed URL has an invalid port: {value}') from None
    host = parts.hostname.lower().rstrip('.')
    require(host != 'localhost' and not any(host.endswith(suffix) for suffix in LOCAL_HOST_SUFFIXES),
            f'Public feed URL must point to a public host: {value}')
    if not allow_invalid:
        require(host != 'invalid' and not host.endswith('.invalid'),
                f'Public feed URL must point to a public host: {value}')
    ip = _parse_ip(host)
    if ip is not None:
        require(ip.is_global and not ip.is_multicast,
                f'Public feed URL must not target a private or multicast address: {value}')
    else:
        require('.' in host, f'Public feed URL needs a domain name: {value}')
    return value


def web_link(value):
    """A story's link as https, or None when it cannot be one. Pages only link to https, and sources
    still report http addresses of sites that serve https, so a public http address is upgraded.
    One with its own port is not: https would not answer there."""
    try:
        parts = urlsplit(value.strip() if isinstance(value, str) else '')
        port = parts.port
    except ValueError:
        return None
    if not parts.hostname or parts.username or parts.password:
        return None
    if parts.scheme == 'https':
        return value.strip()
    if parts.scheme != 'http' or port not in (None, 80) or '.' not in parts.hostname:
        return None
    return urlunsplit(parts._replace(scheme='https', netloc=parts.netloc.removesuffix(':80').removesuffix(':')))


SYSTEM_ROOTS = '/etc/ssl/cert.pem'  # macOS ships this bundle; python.org builds do not look there


def tls_context():
    """The default certificates, else the system's own bundle for a Python that was installed without any."""
    context = ssl.create_default_context()
    folder = ssl.get_default_verify_paths().capath  # read lazily, so its certificates are not counted as loaded
    if not context.cert_store_stats()['x509_ca'] and not (folder and any(Path(folder).iterdir())):
        require(Path(SYSTEM_ROOTS).is_file(),
                'This Python has no certificates for HTTPS. Set SSL_CERT_FILE to a certificate bundle.')
        context.load_verify_locations(cafile=SYSTEM_ROOTS)
    return context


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
