#!/usr/bin/env python3
"""Mozilla's update file format (MAR): write, read, sign and check.

A MAR holds the packed files of one release and a small block that names the update channel and
the version. The updater inside the browser checks one RSA signature over the whole file, header
and names included, before it uses anything from it. The format is described in the source of
Firefox, in modules/libmar; every number is big-endian:

    "MAR1", offset of the index (4 bytes), size of the file (8)
    number of signatures (4), then for each: algorithm (4), length (4), the signature
    number of other blocks (4), then for each: length (4), kind (4), content
    the packed files, one after the other
    length of the index (4), then for each file: offset (4), length (4), Unix mode (4), name, 0

Why not Mozilla's own tools: they are programs that a build makes for one platform. This is the
same code everywhere, so what the tests check is what the release uses, and the job that holds the
signing key runs nothing but this file and `openssl`. Python standard library only.
"""
import contextlib
import os
import re
import struct
import subprocess
import sys
import tempfile

MAGIC = b"MAR1"
SHA384_RSA = 2          # the only kind of signature that the updater accepts
PRODUCT_BLOCK = 1       # channel and version, each with a 0 at the end, padded with zeros
CHANNEL_ROOM, VERSION_ROOM = 64, 32
MAX_BYTES = 500 * 1024 * 1024   # the updater refuses bigger files
KEY_BITS = 4096
# On a Mac, the program that every Mac has: the project owner makes the real keys with it.
OPENSSL = "/usr/bin/openssl" if sys.platform == "darwin" else "openssl"


class MarError(Exception):
    pass


class Mar:
    """A MAR in memory. `signature` is None as long as the file is not signed."""

    def __init__(self, channel, version, entries, signature=None):
        for text, room, what in ((channel, CHANNEL_ROOM, "channel"), (version, VERSION_ROOM, "version")):
            if not re.fullmatch(r"[A-Za-z0-9._-]+", text) or len(text) >= room:
                raise MarError(f"unusable {what} for an update file: {text!r}")
        names = [name for name, _mode, _content in entries]
        if not names or len(set(names)) != len(names):
            raise MarError("an update file needs at least one file, and no name twice")
        self.channel, self.version, self.signature = channel, version, signature
        self.entries = list(entries)  # (name, Unix mode, packed content)

    def content(self, name):
        for entry, _mode, content in self.entries:
            if entry == name:
                return content
        raise MarError(f"the update file has no {name}")

    def _parts(self, signature_bytes):
        """The file before the signature, the signature, and the file after it."""
        block = struct.pack(">I", SHA384_RSA) + struct.pack(">I", signature_bytes) if signature_bytes else b""
        info = (self.channel.encode() + b"\0" + self.version.encode() + b"\0")
        info = info.ljust(CHANNEL_ROOM + VERSION_ROOM, b"\0")
        blocks = struct.pack(">III", 1, 8 + len(info), PRODUCT_BLOCK) + info
        offset = 16 + 4 + len(block) + signature_bytes + len(blocks)
        contents, index = [], []
        for name, mode, content in self.entries:
            index.append(struct.pack(">III", offset, len(content), mode) + name.encode() + b"\0")
            contents.append(content)
            offset += len(content)
        index = b"".join(index)
        size = offset + 4 + len(index)
        if size > MAX_BYTES:
            raise MarError(f"the update file would be {size} bytes; the updater takes {MAX_BYTES} at most")
        head = MAGIC + struct.pack(">IQI", offset, size, 1 if signature_bytes else 0) + block
        return head, b"".join([blocks, *contents, struct.pack(">I", len(index)), index])

    def signed_part(self):
        """What the signature covers: the whole file, except the signature itself."""
        return b"".join(self._parts(KEY_BITS // 8))

    def to_bytes(self):
        head, rest = self._parts(len(self.signature) if self.signature else 0)
        return head + (self.signature or b"") + rest


def parse(data):
    """Read a MAR strictly. Anything unusual is an error, because our own files have nothing unusual."""
    try:
        if data[:4] != MAGIC:
            raise MarError("not an update file")
        index_at, size, signatures = struct.unpack_from(">IQI", data, 4)
        if size != len(data):
            raise MarError("the size in the header is not the size of the file")
        at, signature = 20, None
        if signatures > 1:
            raise MarError("more than one signature")
        if signatures:
            kind, length = struct.unpack_from(">II", data, at)
            if kind != SHA384_RSA or length != KEY_BITS // 8:
                raise MarError("not an RSA-4096 signature with SHA-384")
            signature, at = data[at + 8:at + 8 + length], at + 8 + length
        blocks, length, kind = struct.unpack_from(">III", data, at)
        if (blocks, kind) != (1, PRODUCT_BLOCK):
            raise MarError("no block with the channel and the version")
        channel, version, *padding = data[at + 12:at + 4 + length].split(b"\0")
        if any(padding):
            raise MarError("something is hidden behind the channel and the version")
        end, entries = at + 4 + length, []
        index_size, = struct.unpack_from(">I", data, index_at)
        at = index_at + 4
        if at + index_size != len(data):
            raise MarError("the index does not reach to the end of the file")
        while at < len(data):
            offset, length, mode = struct.unpack_from(">III", data, at)
            stop = data.index(b"\0", at + 12)
            if offset != end or offset + length > index_at:
                raise MarError("the files do not follow each other")
            entries.append((data[at + 12:stop].decode(), mode, data[offset:offset + length]))
            at, end = stop + 1, offset + length
        if end != index_at:
            raise MarError("there is something between the files and the index")
    except (struct.error, ValueError) as e:
        raise MarError(f"damaged update file: {e}") from e
    return Mar(channel.decode(), version.decode(), entries, signature)


def read(path):
    if os.path.getsize(path) > MAX_BYTES:
        raise MarError(f"{path} is too big for an update file")
    with open(path, "rb") as f:
        return parse(f.read())


def write(path, mar):
    with open(path, "wb") as f:
        f.write(mar.to_bytes())


# ---------------------------------------------------------------------------------- signatures

@contextlib.contextmanager
def _hand_over(key):
    """A place where one program can read the private key once: a pipe, so that the key is never on
    the command line and never on the disk. Windows has no such pipes. Only rehearsals sign there,
    with a key that was made for the occasion."""
    if os.name == "nt":
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "key.pem")
            with open(path, "wb") as f:
                f.write(key)
            yield path, ()
        return
    reader, writer = os.pipe()
    try:
        with open(writer, "wb") as f:
            f.write(key)  # a pipe takes 64 KB at once; a key has about 3
        yield f"/dev/fd/{reader}", (reader,)
    finally:
        os.close(reader)


def openssl(*args, data=None, key=None):
    """The output of an openssl command. The argument "KEY" stands for the private key."""
    with _hand_over(key) if key is not None else contextlib.nullcontext((None, ())) as (path, keep):
        command = [OPENSSL, *(path if arg == "KEY" else arg for arg in args)]
        try:
            run = subprocess.run(command, input=data if data is not None else b"", capture_output=True,
                                 pass_fds=keep, check=False)
        except FileNotFoundError as e:
            raise MarError("openssl is not installed") from e
    if run.returncode:
        # With a private key in the game, say only which step failed: no part of it may get into a log.
        reason = "" if key is not None else ": " + run.stderr.decode(errors="replace").strip()[:300]
        raise MarError(f"openssl {args[0]} failed{reason}")
    return run.stdout


def public_key(certificate):
    """The public key of a DER certificate, as PEM. Refuses everything that the updater would."""
    with open(certificate, "rb") as f:
        der = f.read()
    name = os.path.basename(certificate)
    if b"PRIVATE KEY" in der:
        raise MarError(f"{name} is a PRIVATE key. If it was ever published, make a new one")
    if not der.startswith(b"\x30\x82"):
        raise MarError(f"{name} is not a certificate in DER format")
    pem = openssl("x509", "-inform", "DER", "-noout", "-pubkey", data=der)
    text = openssl("pkey", "-pubin", "-noout", "-text", data=pem).decode()
    if f"({KEY_BITS} bit)" not in text or "Modulus:" not in text:
        raise MarError(f"{name} does not hold an RSA key with {KEY_BITS} bits")
    return pem


def certificate_format(certificate):
    """1 or 3. The updater takes the public key only, but a new kind should not be a surprise."""
    with open(certificate, "rb") as f:
        return 3 if f.read(13)[8:] == b"\xa0\x03\x02\x01\x02" else 1  # format 1 has no such field


def _sign(data, private_key):
    signature = openssl("dgst", "-sha384", "-sign", "KEY", data=data, key=private_key)
    if len(signature) != KEY_BITS // 8:
        raise MarError(f"the signing key is not an RSA key with {KEY_BITS} bits")
    return signature


def _verify(data, signature, certificate):
    with tempfile.TemporaryDirectory() as folder:
        files = os.path.join(folder, "key.pem"), os.path.join(folder, "signature")
        for path, content in zip(files, (public_key(certificate), signature)):
            with open(path, "wb") as f:
                f.write(content)
        try:
            openssl("dgst", "-sha384", "-verify", files[0], "-signature", files[1], data=data)
        except MarError:
            raise MarError(f"the signature does not belong to {os.path.basename(certificate)}") from None


def verify(mar, certificate):
    """Raise MarError unless the certificate's key signed exactly this file."""
    if not mar.signature:
        raise MarError("the update file is not signed")
    _verify(mar.signed_part(), mar.signature, certificate)


def sign(mar, private_key, certificate):
    """Sign with a PEM key (bytes), and check the result against the certificate."""
    if mar.signature:
        raise MarError("the update file is already signed")
    signed = Mar(mar.channel, mar.version, mar.entries, _sign(mar.signed_part(), private_key))
    verify(signed, certificate)
    return signed


def check_key(private_key, certificate):
    """Raise MarError unless the private key and the certificate belong together."""
    question = b"Do this key and this certificate belong together?"
    answer = _sign(question, private_key)
    public_key(certificate)  # says by itself what is wrong with a certificate
    try:
        _verify(question, answer, certificate)
    except MarError:
        raise MarError(f"the private key and {os.path.basename(certificate)} do not belong together. "
                       "They have to come from the same run of the command that makes them") from None


def throwaway_key(certificate):
    """Make a key for a rehearsal or a test, and write its certificate. Nobody else trusts it. It is
    the command with which the project owner makes a real key (update/README.md)."""
    # On a Mac (LibreSSL) it gives a certificate of the old format 1. OpenSSL gives format 3, like all of
    # Mozilla's and like update/beta.der. OpenSSL is asked for 1, the kind that Mozilla's own builds don't try.
    version = re.match(rb"OpenSSL (\d+)\.(\d+)", openssl("version"))
    with tempfile.TemporaryDirectory() as folder:
        path, settings, like_a_mac = os.path.join(folder, "key.pem"), os.path.join(folder, "openssl.cnf"), []
        if version:
            with open(settings, "w", encoding="ascii") as f:
                f.write("[req]\ndistinguished_name = name\n[name]\n")  # the usual ones ask for format 3
            like_a_mac = ["-config", settings] + ["-x509v1"] * ((int(version[1]), int(version[2])) >= (3, 2))
        openssl("req", "-x509", *like_a_mac, "-newkey", f"rsa:{KEY_BITS}", "-sha384", "-nodes", "-days", "7300",
                "-subj", "/CN=throwaway", "-keyout", path, "-outform", "DER", "-out", certificate)
        with open(path, "rb") as f:
            key = f.read()
    return key
