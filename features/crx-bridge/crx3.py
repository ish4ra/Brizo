# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Read Chrome extension packages (CRX3) and check them before anything uses them.

A CRX3 file is "Cr24", the format version, the length of a header, the header and a ZIP archive.
The header is a protobuf message (crx3.proto in Chromium) with the extension's ID and signatures
over that ID and the archive. An extension's ID is made from its developer's public key, so a valid
signature with that key proves that the ID wasn't borrowed from another extension.

`load()` and `read()` therefore return only packages whose signatures are all valid, and whose files
all have harmless names. There is no switch to skip either check.
"""
import dataclasses
import hashlib
import io
import json
import pathlib
import re
import shutil
import stat
import struct
import zipfile
import zlib
from collections.abc import Mapping

MAGIC = b"Cr24"
VERSION = 3
SIGNED_PREFIX = b"CRX3 SignedData\x00"

MAX_PACKAGE_SIZE = 512 * 1024 ** 2
MAX_UNPACKED_SIZE = 1024 ** 3
MAX_READ_SIZE = 64 * 1024 ** 2  # for one file that is searched as a whole, such as a script
MAX_FILES = 50_000


class CrxError(Exception):
    """This file can't be used. The text is written for the user."""


class SignatureError(CrxError):
    """The package was changed after it was signed, or claims an ID that isn't its own."""


class UnsafeArchiveError(CrxError):
    """The archive could write outside its folder or exhaust the disk."""


@dataclasses.dataclass(frozen=True)
class Package:
    extension_id: str
    signers: frozenset  # SHA-256 (hex) of every public key that signed the package
    archive: "Archive"


def read(path, required_signers=()):
    path = pathlib.Path(path)
    if path.stat().st_size > MAX_PACKAGE_SIZE:
        raise CrxError(f"The package is larger than {MAX_PACKAGE_SIZE // 1024 ** 2} MiB.")
    return load(path.read_bytes(), required_signers)


def load(data, required_signers=()):
    """Check a package and open its archive.

    `required_signers`: fingerprints of keys that must have signed it too, such as a store's key.
    """
    if data[:4] != MAGIC:
        raise CrxError("This is not a Chrome extension package (.crx).")
    if len(data) < 12:
        raise CrxError("The package is cut off.")
    version, header_size = struct.unpack("<II", data[4:12])
    if version != VERSION:
        raise CrxError(f"The package uses format version {version}. Only version 3 is supported; "
                       "Chrome stopped accepting version 2 in 2019.")
    if header_size > len(data) - 12:
        raise CrxError("The package is cut off.")
    header, archive = data[12:12 + header_size], data[12 + header_size:]
    extension_id, signers = _check_signatures(header, archive)
    if not set(required_signers) <= signers:
        raise SignatureError("The package isn't signed by the store it should come from.")
    return Package(extension_id, signers, Archive(archive))


# --- Header and signatures ---------------------------------------------------------------------


def _check_signatures(header, archive):
    fields = list(_protobuf_fields(header))
    signed = dict(fields).get(10000, b"")
    crx_id = dict(_protobuf_fields(signed)).get(1, b"")
    if len(crx_id) != 16:
        raise SignatureError("The package doesn't say which extension it is.")

    digest = hashlib.sha256(SIGNED_PREFIX + struct.pack("<I", len(signed)) + signed)
    digest.update(archive)
    digest = digest.digest()
    signers = set()
    for number, value in fields:
        is_valid = {2: _rsa_signature_is_valid, 3: _ecdsa_signature_is_valid}.get(number)
        if is_valid is None:
            continue
        proof = dict(_protobuf_fields(value))
        key = proof.get(1, b"")
        if not is_valid(key, proof.get(2, b""), digest):
            raise SignatureError("A signature of the package is invalid. The file is damaged or was changed.")
        signers.add(hashlib.sha256(key).hexdigest())
    if not any(signer.startswith(crx_id.hex()) for signer in signers):
        raise SignatureError("The package isn't signed with the key that its extension ID belongs to.")
    # Chrome writes the 32 hexadecimal digits of an ID as the letters a to p.
    return "".join("abcdefghijklmnop"[int(digit, 16)] for digit in crx_id.hex()), frozenset(signers)


def _protobuf_fields(message):
    """Yield (number, value) of each length-delimited field. The header's fields all are."""
    position = 0

    def number():
        nonlocal position
        value = 0
        for shift in range(0, 70, 7):
            if position >= len(message):
                raise CrxError("The package header is cut off.")
            byte = message[position]
            position += 1
            value |= (byte & 0x7F) << shift
            if byte < 0x80:
                return value
        raise CrxError("The package header is damaged.")

    while position < len(message):
        tag = number()
        field, wire_type = tag >> 3, tag & 7
        if field == 0 or wire_type not in (0, 1, 2, 5):
            raise CrxError("The package header is damaged.")
        if wire_type == 0:
            number()
            continue
        size = number() if wire_type == 2 else {1: 8, 5: 4}[wire_type]
        value = message[position:position + size]
        if len(value) != size:
            raise CrxError("The package header is cut off.")
        position += size
        if wire_type == 2:
            yield field, value


def _der(data, tag):
    """Split the first element off DER data: (its content, the rest)."""
    size, start = (data[1], 2) if len(data) > 1 else (0, 2)
    if size >= 0x80:
        start += size & 0x7F
        size = int.from_bytes(data[2:start], "big")
    content = data[start:start + size]
    if data[:1] != bytes([tag]) or len(content) != size:
        raise SignatureError("A key or signature in the package is damaged.")
    return content, data[start + size:]


RSA = bytes.fromhex("06092a864886f70d0101010500")
ECDSA_P256 = bytes.fromhex("06072a8648ce3d020106082a8648ce3d030107")


def _public_key(key, algorithm):
    """The key inside an X.509 SubjectPublicKeyInfo block."""
    content, rest = _der(key, 0x30)
    identifier, content = _der(content, 0x30)
    bits, more = _der(content, 0x03)
    if rest or more or identifier != algorithm or bits[:1] != b"\0":
        raise SignatureError("The package uses a kind of key that isn't allowed.")
    return bits[1:]


def _two_numbers(sequence):
    content, rest = _der(sequence, 0x30)
    first, content = _der(content, 0x02)
    second, content = _der(content, 0x02)
    if rest or content:
        raise SignatureError("A key or signature in the package is damaged.")
    return int.from_bytes(first, "big"), int.from_bytes(second, "big")


# The RSA signatures are PKCS#1 v1.5 with SHA-256. (The comment in crx3.proto says PSS, but
# Chromium writes these.) The expected block is built completely and compared as a whole.
SHA256_INFO = bytes.fromhex("3031300d060960864801650304020105000420")


def _rsa_signature_is_valid(key, signature, digest):
    modulus, exponent = _two_numbers(_public_key(key, RSA))
    size = (modulus.bit_length() + 7) // 8
    number = int.from_bytes(signature, "big")
    if not (1024 <= modulus.bit_length() <= 8192 and exponent % 2 and 3 <= exponent < 2 ** 33
            and len(signature) == size and number < modulus):
        return False
    padding = b"\xff" * (size - 3 - len(SHA256_INFO) - len(digest))
    expected = b"\0\1" + padding + b"\0" + SHA256_INFO + digest
    return pow(number, exponent, modulus) == int.from_bytes(expected, "big")


# NIST P-256: the field, the order of the group, the curve y² = x³ - 3x + B, and the base point.
P = 2 ** 256 - 2 ** 224 + 2 ** 192 + 2 ** 96 - 1
N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
G = (0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296,
     0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5)


def _add(p, q):
    """Add two points of the curve. None is the point at infinity."""
    if p is None or q is None:
        return p or q
    if p[0] == q[0]:
        if (p[1] + q[1]) % P == 0:
            return None
        slope = (3 * p[0] * p[0] - 3) * pow(2 * p[1], -1, P)
    else:
        slope = (q[1] - p[1]) * pow(q[0] - p[0], -1, P)
    x = (slope * slope - p[0] - q[0]) % P
    return x, (slope * (p[0] - x) - p[1]) % P


def _multiply(factor, point):
    result = None
    while factor:
        if factor & 1:
            result = _add(result, point)
        point = _add(point, point)
        factor >>= 1
    return result


def _ecdsa_signature_is_valid(key, signature, digest):
    point = _public_key(key, ECDSA_P256)
    x, y = int.from_bytes(point[1:33], "big"), int.from_bytes(point[33:], "big")
    if len(point) != 65 or point[0] != 4 or x >= P or y >= P or (y * y - x * x * x + 3 * x - B) % P:
        return False
    r, s = _two_numbers(signature)
    if not (1 <= r < N and 1 <= s < N):
        return False
    inverse = pow(s, -1, N)
    result = _add(_multiply(int.from_bytes(digest, "big") * inverse % N, G),
                  _multiply(r * inverse % N, (x, y)))
    return result is not None and result[0] % N == r


# --- Archive -----------------------------------------------------------------------------------

def quoted(name):
    """A file name for a message. Control characters in it can't do anything to a terminal."""
    return re.sub("[\x7f-\x9f]", lambda match: f"\\u{ord(match[0]):04x}", json.dumps(name, ensure_ascii=False))


WINDOWS_DEVICE = re.compile(r"(?i)(con|prn|aux|nul|com[0-9]|lpt[0-9])(\.|$)")


def check_name(name):
    """Refuse a file name that could end up anywhere but inside the target folder.

    The rules are those of all systems at once: Windows treats "\\", "C:" and "file " specially.
    """
    if re.search(r"[\\:\0-\x1f\x7f-\x9f]", name):
        raise UnsafeArchiveError(f"The package contains a file with a forbidden name: {quoted(name)}")
    for part in name.split("/"):
        # An empty part means "/file" or "a//b"; "." and ".." end in a dot, too.
        if not part or part[-1] in ". " or WINDOWS_DEVICE.match(part):
            raise UnsafeArchiveError(f"The package contains a file with a forbidden name: {quoted(name)}")


class Archive(Mapping):
    """The files of a package: name -> content. Folders aren't listed."""

    def __init__(self, data):
        if data[:4] != b"PK\x03\x04":
            raise CrxError("The package contains no ZIP archive.")
        try:
            # Like Chrome, read all names as UTF-8, even if the archive doesn't say that they are.
            self._zip = zipfile.ZipFile(io.BytesIO(data), metadata_encoding="utf-8")
        except (zipfile.BadZipFile, NotImplementedError, ValueError) as error:
            raise CrxError("The archive in the package is damaged.") from error
        entries = self._zip.infolist()
        if len(entries) > MAX_FILES:
            raise UnsafeArchiveError(f"The package contains more than {MAX_FILES} files.")
        if sum(entry.file_size for entry in entries) > MAX_UNPACKED_SIZE:
            raise UnsafeArchiveError(f"The package would unpack to more than {MAX_UNPACKED_SIZE // 1024 ** 2} MiB.")
        self._entries = {}
        folders = set()
        for entry in entries:
            # `filename` is shortened by Python if it contains a zero byte; `orig_filename` isn't.
            name = entry.orig_filename
            check_name(name.removesuffix("/"))
            folders.update(name[:index] for index, letter in enumerate(name) if letter == "/")
            if name.endswith("/"):
                continue
            if name in self._entries:
                raise UnsafeArchiveError(f"The package contains two files with the name {quoted(name)}.")
            if stat.S_ISLNK(entry.external_attr >> 16):
                raise UnsafeArchiveError(f"The package contains a link instead of a file: {quoted(name)}")
            if entry.flag_bits & 0x61 or entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                raise CrxError(f"The package contains a file that is encrypted or packed in an unusual way: {quoted(name)}")
            self._entries[name] = entry
        for name in folders & self._entries.keys():
            raise UnsafeArchiveError(f"The package uses {quoted(name)} as a file and as a folder.")

    def __getitem__(self, name):
        if self._entries[name].file_size > MAX_READ_SIZE:
            raise CrxError(f"A file in the package is too large to be checked: {quoted(name)}")
        content = io.BytesIO()
        self.copy(name, content)
        return content.getvalue()

    def copy(self, name, target):
        """Write a file's content to the open file `target`, piece by piece."""
        entry = self._entries[name]
        try:
            with self._zip.open(entry) as source:
                shutil.copyfileobj(source, target)
        except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, ValueError) as error:
            raise CrxError(f"A file in the package is damaged: {quoted(name)}") from error

    def __contains__(self, name):
        return name in self._entries

    def __iter__(self):
        return iter(self._entries)

    def __len__(self):
        return len(self._entries)

    def extract(self, folder):
        """Unpack all files into a new or empty folder."""
        folder = pathlib.Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        if any(folder.iterdir()):
            raise CrxError(f"The folder {folder} is not empty.")
        root = folder.resolve()
        for name in self:
            target = root.joinpath(*name.split("/"))
            # check_name() already rules this out. This guards against a mistake there.
            if not target.resolve().is_relative_to(root):
                raise UnsafeArchiveError(f"The package contains a file with a forbidden name: {quoted(name)}")
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                with open(target, "xb") as file:
                    self.copy(name, file)
            except FileExistsError as error:
                raise CrxError(f"This disk can't hold two files whose names differ only in case: {quoted(name)}") from error
