"""Why a public NetApp page cannot be read on this machine: python tools/tls_diag.py [host ...]
For each host it tries (1) the system certificate roots, (2) the roots plus the public bundle shipped in reference/cacert.pem, and when both fail it prints who issued the
certificate the connection was given, so you can tell a missing root from a TLS-inspection proxy (a proxy shows its own name as the issuer: its root certificate
then has to be added to the Windows store, or set ARIA_CA_BUNDLE to a file holding it, or ask for the host to be bypassed). Sends nothing but the TLS handshake."""
import os
import socket
import ssl
import sys
import tempfile

HOSTS = ['security.netapp.com', 'docs.netapp.com', 'kb.netapp.com', 'www.netapp.com']
BUNDLE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'reference', 'cacert.pem')


def _try(host, ctx):
    try:
        with socket.create_connection((host, 443), timeout=15) as sock:
            with ctx.wrap_socket(sock, server_hostname=host) as s:
                return True, ''.join(v[0][1] for v in s.getpeercert().get('issuer', []) if v[0][0] == 'commonName')
    except Exception as e:
        return False, str(e)[:140]


def _issuer(host):
    """The issuer of the certificate the host presents, read without verifying it."""
    try:
        pem = ssl.get_server_certificate((host, 443), timeout=15)
        with tempfile.NamedTemporaryFile('w', suffix='.pem', delete=False) as fh:
            fh.write(pem)
            name = fh.name
        try:
            d = ssl._ssl._test_decode_cert(name)
        finally:
            os.unlink(name)
        return ', '.join('%s=%s' % (k, v) for rdn in d.get('issuer', []) for k, v in rdn)
    except Exception as e:
        return 'not readable (' + str(e)[:80] + ')'


def main(hosts):
    print('Python', sys.version.split()[0], '|', ssl.OPENSSL_VERSION)
    plain = ssl.create_default_context()
    full = ssl.create_default_context()
    try:
        with open(BUNDLE, "r", encoding="ascii", errors="replace") as _fh:   # read here: OpenSSL opening the file by path blocked on a cloud drive
            full.load_verify_locations(cadata=_fh.read())
    except Exception as e:
        print('Could not load', BUNDLE, e)
    bad = 0
    for h in hosts:
        ok1, r1 = _try(h, plain)
        ok2, r2 = _try(h, full)
        print('%-22s system roots: %-4s with shipped bundle: %-4s' % (h, 'OK' if ok1 else 'FAIL', 'OK' if ok2 else 'FAIL'))
        if not ok2:
            bad += 1
            print('   error :', r2)
            print('   issuer:', _issuer(h))
    print('All hosts verify.' if not bad else '%d host(s) do not verify; see the issuer lines above.' % bad)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:] or HOSTS))
