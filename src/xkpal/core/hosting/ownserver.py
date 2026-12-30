"""Settings to copy into a web server that the user runs, so that names lead from there to this app.

They start without encryption, because each of these programs gets its certificate in its own way. What visitors come over
is passed on, so the app knows when it is encrypted.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

SERVERS = (("nginx", "nginx"), ("apache", "Apache"), ("caddy", "Caddy"), ("iis", "IIS"))


def _nginx(strName: str, intPort: int) -> str:
    """One name for nginx."""
    return f"""server {{
    listen 80;
    listen [::]:80;
    server_name {strName};
    client_max_body_size 0;
    location / {{
        proxy_pass http://127.0.0.1:{intPort};
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header Connection "";
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_buffering off;
        proxy_request_buffering off;
        proxy_read_timeout 1h;
    }}
}}
"""


def _apache(strName: str, intPort: int) -> str:
    """One name for Apache."""
    return f"""<VirtualHost *:80>
    ServerName {strName}
    ProxyPreserveHost On
    ProxyRequests Off
    ProxyTimeout 3600
    AllowEncodedSlashes NoDecode
    RequestHeader unset X-Forwarded-For
    RequestHeader set X-Forwarded-Proto expr=%{{REQUEST_SCHEME}}
    ProxyPass /.well-known/acme-challenge/ !
    ProxyPass / http://127.0.0.1:{intPort}/ nocanon flushpackets=on
    ProxyPassReverse / http://127.0.0.1:{intPort}/
</VirtualHost>
"""


def _caddy(strName: str, intPort: int) -> str:
    """One name for Caddy."""
    return f"{strName} {{\n    reverse_proxy 127.0.0.1:{intPort}\n}}\n"


# What IIS needs once: the proxy itself, the name visitors typed, and leave to say what they came over.
_IIS_FIRST = r"""# In PowerShell, as administrator. IIS needs URL Rewrite and Application Request Routing for this.
Import-Module WebAdministration
& "$env:windir\System32\inetsrv\appcmd.exe" set config -section:system.webServer/proxy /enabled:True /preserveHostHeader:True /reverseRewriteHostInResponseHeaders:False /includePortInXForwardedFor:False /responseBufferLimit:0 /timeout:01:00:00 /commit:apphost
$strVariables = "system.webServer/rewrite/allowedServerVariables"
if (-not (Get-WebConfigurationProperty -PSPath "MACHINE/WEBROOT/APPHOST" -Filter "$strVariables/add[@name='HTTP_X_FORWARDED_PROTO']" -Name "name")) {
    Add-WebConfigurationProperty -PSPath "MACHINE/WEBROOT/APPHOST" -Filter $strVariables -Name "." -Value @{ name = "HTTP_X_FORWARDED_PROTO" }
}
"""


def _iis(strName: str, intPort: int) -> str:
    """One name for IIS: a site of its own, with a folder that only holds these settings."""
    return f"""
$strFolder = "$env:SystemDrive\\inetpub\\{strName}"
New-Item -ItemType Directory -Force $strFolder | Out-Null
Set-Content -Path "$strFolder\\web.config" -Encoding UTF8 -Value @'
<?xml version="1.0" encoding="UTF-8"?>
<configuration>
  <system.webServer>
    <security><requestFiltering allowDoubleEscaping="true"><requestLimits maxAllowedContentLength="4294967295" /></requestFiltering></security>
    <rewrite><rules useOriginalURLEncoding="false">
      <rule name="App" stopProcessing="true">
        <match url=".*" />
        <conditions><add input="{{CACHE_URL}}" pattern="^(https?)://" /></conditions>
        <serverVariables><set name="HTTP_X_FORWARDED_PROTO" value="{{C:1}}" /></serverVariables>
        <action type="Rewrite" url="http://127.0.0.1:{intPort}{{UNENCODED_URL}}" appendQueryString="false" />
      </rule>
    </rules></rewrite>
  </system.webServer>
</configuration>
'@
if (-not (Get-Website -Name "{strName}")) {{
    New-Website -Name "{strName}" -HostHeader "{strName}" -Port 80 -PhysicalPath $strFolder | Out-Null
}}
"""


_TEXTS = {"nginx": _nginx, "apache": _apache, "caddy": _caddy, "iis": _iis}


def text_for(strServer: str, dicNames: Mapping[str, int]) -> str:
    """The settings for one of the web servers. Each name leads to a port on this computer."""
    strFirst = {"iis": _IIS_FIRST, "apache": "# Needs once: a2enmod proxy proxy_http headers\n"}.get(strServer, "")
    return strFirst + "\n".join(_TEXTS[strServer](strName, intPort) for strName, intPort in dicNames.items())


def certificate_words(strServer: str, itrNames: Iterable[str]) -> str:
    """How the names get encrypted there."""
    if strServer == "caddy":
        return "Caddy gets the certificate by itself."
    if strServer == "iis":
        return "Add a certificate in IIS, under Bindings."
    strNames = " ".join(f"-d {strName}" for strName in itrNames)
    return f"For the certificate, run: certbot --{strServer} {strNames}"
