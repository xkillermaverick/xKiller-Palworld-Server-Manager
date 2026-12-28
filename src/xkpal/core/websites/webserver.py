"""Settings for the web server behind the websites. Each website has a port of its own on this computer.

Names and certificates are not its business: core/hosting/front.py has those, or another program that somebody already
uses. All three web servers do the same here, and refuse the same files.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from ..files import write_atomic
from ..hosting.front import FIRST, apache_parts, quoted
from ..hosting.kit import Kit
from ..hosting.makers import CADDY, NGINX, Program
from ..layout import WINDOWS
from ..settings import WebsiteSettings

# Files no visitor should get, whatever is in the folder: hidden ones, copies, keys, settings and lists of parts.
_ENDINGS = (
    "bak|old|orig|save|swp|swo|tmp|sql|sqlite|sqlite3|db|log|ini|env|sh|bash|bat|cmd|ps1|pem|key|pfx|p12|"
    "ya?ml|toml|neon|dist|inc|phps|phar|phtml|php[3-8]|lock|tpl|twig"
)
_NAMES = "composer\\.json|package(-lock)?\\.json|web\\.config|dockerfile|makefile|thumbs\\.db|desktop\\.ini"
_COPIES = f"(~|\\.({_ENDINGS})(\\.(gz|zip|bz2|xz|7z))?)$|/({_NAMES})$"
# Windows opens a file under more than one name. None of the others is needed.
_TRICKS = r"[:\\]|[. ](/|$)|~[0-9]"
HIDDEN = r"/\."
ALLOWED = r"^/\.well-known(/[^./][^/]*)*/?$"
REFUSED = f"{_COPIES}|{_TRICKS}"
SOURCES = r"\.php(/|$)"
# Where visitors put files. PHP does not run there, so a file that got in by a trick stays a file.
UPLOADS = r"/(uploads?|files|media|images?|img|avatars|attachments|tmp|temp|cache)/(.*/)?[^/]*\.php(/|$)"

# What each kind of file is called. The systems' own lists differ, and Windows has none.
_TYPES = {
    "text/html": "html htm",
    "text/css": "css",
    "text/javascript": "js mjs",
    "text/plain": "txt",
    "text/markdown": "md",
    "text/csv": "csv",
    "text/xml": "xml",
    "text/calendar": "ics",
    "text/vtt": "vtt",
    "application/json": "json map",
    "application/ld+json": "jsonld",
    "application/manifest+json": "webmanifest",
    "application/rss+xml": "rss",
    "application/atom+xml": "atom",
    "application/pdf": "pdf",
    "application/wasm": "wasm",
    "application/zip": "zip",
    "application/gzip": "gz",
    "application/x-7z-compressed": "7z",
    "application/epub+zip": "epub",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
    "image/avif": "avif",
    "image/gif": "gif",
    "image/jpeg": "jpg jpeg",
    "image/png": "png",
    "image/svg+xml": "svg svgz",
    "image/webp": "webp",
    "image/x-icon": "ico",
    "font/woff": "woff",
    "font/woff2": "woff2",
    "font/ttf": "ttf",
    "font/otf": "otf",
    "audio/mpeg": "mp3",
    "audio/ogg": "ogg oga opus",
    "audio/wav": "wav",
    "audio/mp4": "m4a",
    "audio/flac": "flac",
    "video/mp4": "mp4 m4v",
    "video/webm": "webm",
    "video/quicktime": "mov",
}
_SMALLER = "text/css text/javascript text/plain text/markdown text/csv text/xml application/json application/ld+json"
_SMALLER += " application/manifest+json application/rss+xml application/atom+xml image/svg+xml application/wasm"
_NOTHING = "<!doctype html><title>404</title><h1>404</h1>"


@dataclass(frozen=True, slots=True)
class Place:
    """One website, and where its PHP listens: a file on Linux and Mac, and a port on Windows."""

    objSite: WebsiteSettings
    pthSocket: Path | None = None
    intPhpPort: int = 0

    @property
    def php(self) -> bool:
        """Says if PHP runs for it."""
        return self.pthSocket is not None or bool(self.intPhpPort)

    @property
    def folder(self) -> Path:
        """Where its files are."""
        return Path(self.objSite.strFolder)

    @property
    def start(self) -> str:
        """The page that opens when an address is not there, or nothing."""
        return ("/index.php" if self.php else "/index.html") if self.objSite.blnFirstPage else ""


def command(objKit: Kit, objProgram: Program, lstPlaces: Sequence[Place]) -> list[str]:
    """Writes the settings, and says what to start."""
    pthData = objKit.data(objProgram) / "websites"
    pthData.mkdir(exist_ok=True)
    pthProgram = objKit.file(objProgram)
    if objProgram is CADDY:
        pthSettings = pthData / "Caddyfile"
        write_atomic(pthSettings, _caddy(pthData, lstPlaces).encode())
        return [str(pthProgram), "run", "--config", str(pthSettings), "--adapter", "caddyfile"]
    (pthData / "temp").mkdir(exist_ok=True)
    pthSettings = pthData / f"{objProgram.strId}.conf"
    if objProgram is NGINX:
        write_atomic(pthSettings, _nginx(pthData, lstPlaces).encode())
        return [str(pthProgram), "-p", str(pthData), "-c", str(pthSettings), "-e", "stderr"]
    strTypes = "\n".join(f"{strType} {strEndings}" for strType, strEndings in _TYPES.items())
    write_atomic(pthData / "mime.types", strTypes.encode())
    write_atomic(pthSettings, _apache(pthData, pthProgram, lstPlaces).encode())
    return [str(pthProgram), "-f", str(pthSettings), *([] if WINDOWS else ["-D", "FOREGROUND"])]


# Caddy


def _caddy(pthData: Path, lstPlaces: Sequence[Place]) -> str:
    """The settings of Caddy."""
    strPlaces = "\n".join(_place_for_caddy(objPlace) for objPlace in lstPlaces)
    return f"""{FIRST}{{
	admin off
	persist_config off
	auto_https off
	skip_install_trust
	storage file_system {quoted(pthData / "storage")}
	servers {{
		trusted_proxies static 127.0.0.1/32 ::1/128
	}}
	log default {{
		output stderr
		format json
		level WARN
	}}
}}

{strPlaces}"""


def _place_for_caddy(objPlace: Place) -> str:
    """One website in the settings of Caddy."""
    objSite = objPlace.objSite
    strPhp = ""
    if objPlace.php:
        strWhere = f"unix/{objPlace.pthSocket}" if objPlace.pthSocket else f"127.0.0.1:{objPlace.intPhpPort}"
        # A script that is not there must never reach PHP, which would go looking for another one.
        strGuard = "" if objPlace.start else "\terror @missing 404\n"
        strPhp = f"""	@missing {{
		path_regexp (?i){SOURCES}
		not file {{
			try_files {{path}}
			split_path .php
		}}
	}}
{strGuard}	@safe {{
		remote_ip 127.0.0.1/32 ::1/128
		header X-Forwarded-Proto https
	}}
	vars @safe https on
	php_fastcgi {strWhere} {{
		try_files {{path}} {{path}}/index.php {{path}}/index.html {objPlace.start or "=404"}
		env HTTPS {{vars.https}}
		env REMOTE_ADDR {{client_ip}}
		read_timeout {objSite.intSeconds + 10}s
	}}
"""
    elif objPlace.start:
        strPhp = f"\ttry_files {{path}} {{path}}/ {objPlace.start}\n"
    strMore = f"|{_sources(objPlace)}" if _sources(objPlace) else ""
    return f"""http://:{objSite.intPort} {{
	bind {_listens(objSite)}
	root * {quoted(objPlace.folder)}
	@hidden {{
		path_regexp {HIDDEN}
		not path_regexp {ALLOWED}
	}}
	error @hidden 404
	@refused path_regexp `(?i){REFUSED}{strMore}`
	error @refused 404
	request_body {{
		max_size {objSite.intUploadMb + 8}MB
	}}
	encode zstd gzip
	header {{
		-Server
		-X-Powered-By
		?X-Content-Type-Options nosniff
		?X-Frame-Options SAMEORIGIN
		?Referrer-Policy strict-origin-when-cross-origin
	}}
{strPhp}	file_server
	handle_errors 404 {{
		@own file /404.html
		handle @own {{
			rewrite * /404.html
			file_server {{
				status 404
			}}
		}}
		handle {{
			header Content-Type text/html
			respond "{_NOTHING}" 404
		}}
	}}
}}
"""


def _listens(objSite: WebsiteSettings) -> str:
    """The address it listens on: this computer alone, or this network too."""
    return "0.0.0.0" if objSite.blnHome and not objSite.blnSetup else "127.0.0.1"


def _sources(objPlace: Place) -> str:
    """The scripts nobody may open. Without PHP a visitor would get to read them, passwords and all."""
    if not objPlace.php:
        return SOURCES
    return "" if objPlace.objSite.blnPhpInUploads else UPLOADS


def _all_refused(objPlace: Place) -> str:
    """Everything that is refused, in one expression for nginx and Apache."""
    strHidden = f"(?!{ALLOWED[1:]})(^|.*){HIDDEN}"
    return "|".join(filter(None, (f"^{strHidden}", REFUSED, _sources(objPlace))))


# nginx


def _nginx(pthData: Path, lstPlaces: Sequence[Place]) -> str:
    """The settings of nginx."""
    strTemps = "\n".join(
        f"    {strKind}_temp_path {quoted(pthData / 'temp' / strKind)};"
        for strKind in ("client_body", "proxy", "fastcgi", "uwsgi", "scgi")
    )
    strTypes = "\n".join(f"        {strType} {strEndings};" for strType, strEndings in _TYPES.items())
    strPlaces = "\n".join(_place_for_nginx(objPlace) for objPlace in lstPlaces)
    strMaps = "\n".join(
        f'    map $upstream_http_{strName} ${strName} {{ "" "{strUsual}"; default ""; }}'
        for strName, strUsual in (
            ("x_content_type_options", "nosniff"),
            ("x_frame_options", "SAMEORIGIN"),
            ("referrer_policy", "strict-origin-when-cross-origin"),
        )
    )
    return f"""{FIRST}daemon off;
worker_processes 1;
pid {quoted(pthData / "nginx.pid")};
error_log stderr warn;
events {{ worker_connections 1024; }}
http {{
    access_log off;
    server_tokens off;
    sendfile on;
    absolute_redirect off;
    types {{
{strTypes}
    }}
    default_type application/octet-stream;
    charset utf-8;
    gzip on;
    gzip_proxied any;
    gzip_types {_SMALLER};
{strTemps}
    set_real_ip_from 127.0.0.1;
    real_ip_header X-Forwarded-For;
    map "$realip_remote_addr $http_x_forwarded_proto" $safe {{ "127.0.0.1 https" on; default ""; }}
{strMaps}
{strPlaces}
}}
"""


def _place_for_nginx(objPlace: Place) -> str:
    """One website in the settings of nginx."""
    objSite = objPlace.objSite
    strWhere = f"unix:{objPlace.pthSocket}" if objPlace.pthSocket else f"127.0.0.1:{objPlace.intPhpPort}"
    strPhp = (
        f"""
        location ~* "{SOURCES}" {{
            fastcgi_split_path_info "^(.+?\\.php)(/.*)$";
            set $more $fastcgi_path_info;
            try_files $fastcgi_script_name =404;
            fastcgi_pass {strWhere};
            fastcgi_index index.php;
            fastcgi_read_timeout {objSite.intSeconds + 10}s;
            fastcgi_buffer_size 32k;
            fastcgi_buffers 16 16k;
            fastcgi_hide_header X-Powered-By;
            fastcgi_param PATH_INFO $more;
            fastcgi_param SCRIPT_FILENAME $document_root$fastcgi_script_name;
            fastcgi_param SCRIPT_NAME $fastcgi_script_name;
            fastcgi_param DOCUMENT_ROOT $document_root;
            fastcgi_param DOCUMENT_URI $document_uri;
            fastcgi_param REQUEST_URI $request_uri;
            fastcgi_param QUERY_STRING $query_string;
            fastcgi_param REQUEST_METHOD $request_method;
            fastcgi_param REQUEST_SCHEME $scheme;
            fastcgi_param CONTENT_TYPE $content_type;
            fastcgi_param CONTENT_LENGTH $content_length;
            fastcgi_param GATEWAY_INTERFACE CGI/1.1;
            fastcgi_param SERVER_PROTOCOL $server_protocol;
            fastcgi_param SERVER_SOFTWARE nginx;
            fastcgi_param SERVER_NAME $host;
            fastcgi_param SERVER_ADDR $server_addr;
            fastcgi_param SERVER_PORT $server_port;
            fastcgi_param REMOTE_ADDR $remote_addr;
            fastcgi_param REMOTE_PORT $remote_port;
            fastcgi_param REDIRECT_STATUS 200;
            fastcgi_param HTTPS $safe if_not_empty;
            fastcgi_param HTTP_PROXY "";
        }}"""
        if objPlace.php
        else ""
    )
    strLast = f"{objPlace.start}{'?$args' if objPlace.php else ''}" if objPlace.start else "=404"
    return f"""    server {{
        listen {_listens(objSite)}:{objSite.intPort};
        server_name _;
        root {quoted(objPlace.folder)};
        index {"index.php " if objPlace.php else ""}index.html index.htm;
        client_max_body_size {objSite.intUploadMb + 8}m;
        add_header X-Content-Type-Options $x_content_type_options always;
        add_header X-Frame-Options $x_frame_options always;
        add_header Referrer-Policy $referrer_policy always;
        error_page 404 /404.html;
        location ~* "{_all_refused(objPlace)}" {{ return 404; }}
        location / {{ try_files $uri $uri/ {strLast}; }}{strPhp}
    }}"""


# Apache

_PARTS = (
    "unixd", "authn_core", "authz_core", "authz_host", "access_compat", "authn_file", "authz_user", "auth_basic",
    "mime", "log_config", "alias", "dir", "env", "setenvif", "headers", "expires", "rewrite", "filter", "deflate",
    "remoteip", "proxy", "proxy_fcgi", "autoindex", "negotiation",
)  # fmt: skip


def _apache(pthData: Path, pthProgram: Path, lstPlaces: Sequence[Place]) -> str:
    """The settings of Apache, with the parts that files called .htaccess ask for."""
    strPlaces = "".join(_place_for_apache(objPlace) for objPlace in lstPlaces)
    strListens = "\n".join(f"Listen {_listens(objOne.objSite)}:{objOne.objSite.intPort}" for objOne in lstPlaces)
    strErrors = quoted(pthData / "errors.log") if WINDOWS else '"/dev/stderr"'
    return rf"""{FIRST}ServerRoot {quoted(pthProgram.parents[1] if WINDOWS else pthData)}
{apache_parts(pthProgram, _PARTS)}
DefaultRuntimeDir {quoted(pthData / "temp")}
PidFile {quoted(pthData / "apache.pid")}
TypesConfig {quoted(pthData / "mime.types")}
AddDefaultCharset utf-8
ServerName localhost
ServerTokens Prod
ServerSignature Off
TraceEnable Off
Timeout 300
LogLevel warn
ErrorLog {strErrors}
{strListens}
RemoteIPHeader X-Forwarded-For
RemoteIPInternalProxy 127.0.0.1
AddOutputFilterByType DEFLATE text/html {_SMALLER}
Header unset X-Powered-By
Header setifempty X-Content-Type-Options nosniff
Header setifempty X-Frame-Options SAMEORIGIN
Header setifempty Referrer-Policy strict-origin-when-cross-origin
RequestHeader unset Proxy early
<Directory />
    AllowOverride None
    Require all denied
</Directory>
{strPlaces}"""


def _place_for_apache(objPlace: Place) -> str:
    """One website in the settings of Apache."""
    objSite = objPlace.objSite
    strPhp = ""
    if objPlace.php:
        strWhere = (
            f"proxy:unix:{objPlace.pthSocket}|fcgi://{objSite.strId}/"
            if objPlace.pthSocket
            # The name of the script comes right after it. On Windows that starts with a letter and not with a slash.
            else f"proxy:fcgi://127.0.0.1:{objPlace.intPhpPort}/"
        )
        # The PHP for Windows wants the plain name of the script, without the way it came.
        strPlain = (
            """
    ProxyFCGIBackendType GENERIC
    ProxyFCGISetEnvIf "reqenv('SCRIPT_FILENAME') =~ m#^/*([A-Za-z]:.*)$#" SCRIPT_FILENAME "$1\""""
            if WINDOWS
            else ""
        )
        strPhp = f"""
    ProxyFCGISetEnvIf "true" REDIRECT_STATUS 200{strPlain}
    ProxyTimeout {objSite.intSeconds + 10}
    <FilesMatch "\\.php$">
        <If "-f %{{REQUEST_FILENAME}}">
            SetHandler "{strWhere}"
        </If>
    </FilesMatch>"""
    # Rules in a file called .htaccess take the place of these.
    strFirst = (
        f"""
        RewriteEngine On
        RewriteCond %{{REQUEST_FILENAME}} !-f
        RewriteCond %{{REQUEST_FILENAME}} !-d
        RewriteRule ^ {objPlace.start} [L,NS]"""
        if objPlace.start
        else ""
    )
    strMissing = "\n    ErrorDocument 404 /404.html" if (objPlace.folder / "404.html").is_file() else ""
    return f"""<VirtualHost *:{objSite.intPort}>
    DocumentRoot {quoted(objPlace.folder)}
    LimitRequestBody {(objSite.intUploadMb + 8) * 1024**2}
    DirectoryIndex {"index.php " if objPlace.php else ""}index.html index.htm
    RedirectMatch 404 "(?i){_all_refused(objPlace)}"{strMissing}{strPhp}
    <If "%{{CONN_REMOTE_ADDR}} == '127.0.0.1' && %{{HTTP:X-Forwarded-Proto}} == 'https'">
        SetEnv HTTPS on
    </If>
    <Directory {quoted(objPlace.folder)}>
        Options FollowSymLinks
        AllowOverride All
        Require all granted{strFirst}
    </Directory>
</VirtualHost>
"""


def refuses(strPath: str, *, blnPhp: bool, blnPhpInUploads: bool = False) -> bool:
    """Says if a visitor would be turned away. The same rules as above, for the check of the files."""
    if re.search(HIDDEN, strPath) and not re.search(ALLOWED, strPath):
        return True
    strMore = "" if blnPhp and blnPhpInUploads else UPLOADS if blnPhp else SOURCES
    return re.search("|".join(filter(None, (REFUSED, strMore))), strPath, re.IGNORECASE) is not None
