"""Loaded by every Python process that has this folder on PYTHONPATH (inject.py sets it for
cwltool). Resolves host names to IPv4 only: on a network with broken IPv6, Python tries
IPv6 first and waits for its timeout (about 75 s) on every fetch - cwltool fetches the
$schemas of a component (EDAM, eo-formats) several times per call. Changes nothing a case
checks, only how long the download takes."""

import socket

_getaddrinfo = socket.getaddrinfo


def _ipv4_only(host, port, family=0, *args, **kwargs):
    return _getaddrinfo(host, port, socket.AF_INET, *args, **kwargs)


socket.getaddrinfo = _ipv4_only
