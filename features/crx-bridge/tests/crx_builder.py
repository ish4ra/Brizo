# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Builds real, signed CRX3 packages in memory. The keys are made up for each test run."""
import functools
import hashlib
import io
import json
import pathlib
import random
import struct
import sys
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import crx3  # noqa: E402


def protobuf(number, value):
    def varint(value):
        data = b""
        while value > 0x7F:
            data += bytes([value & 0x7F | 0x80])
            value >>= 7
        return data + bytes([value])
    return varint(number << 3 | 2) + varint(len(value)) + value


def der(tag, content):
    size = len(content)
    length = bytes([size]) if size < 0x80 else bytes([0x82]) + size.to_bytes(2, "big")
    return bytes([tag]) + length + content


def der_number(value):
    return der(0x02, value.to_bytes(value.bit_length() // 8 + 1, "big"))


def is_prime(number, random_source):
    if any(number % small == 0 for small in (3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)):
        return False
    odd, power = number - 1, 0
    while odd % 2 == 0:
        odd, power = odd // 2, power + 1
    for _ in range(20):
        value = pow(random_source.randrange(2, number - 1), odd, number)
        if value in (1, number - 1):
            continue
        for _ in range(power - 1):
            value = value * value % number
            if value == number - 1:
                break
        else:
            return False
    return True


class RsaKey:
    """Small enough to be made quickly. For tests only."""

    field = 2

    def __init__(self, seed, bits=1024):
        source = random.Random(seed)

        def prime():
            while True:
                candidate = source.getrandbits(bits // 2) | 3 << (bits // 2 - 2) | 1
                if candidate % 65537 != 1 and is_prime(candidate, source):
                    return candidate
        p, q = prime(), prime()
        self.modulus = p * q
        self.secret = pow(65537, -1, (p - 1) * (q - 1))
        key = der(0x30, der_number(self.modulus) + der_number(65537))
        self.public = der(0x30, der(0x30, crx3.RSA) + der(0x03, b"\0" + key))

    def sign(self, digest):
        size = (self.modulus.bit_length() + 7) // 8
        block = b"\0\1" + b"\xff" * (size - 3 - 51) + b"\0" + crx3.SHA256_INFO + digest
        return pow(int.from_bytes(block, "big"), self.secret, self.modulus).to_bytes(size, "big")


class EcdsaKey:
    field = 3

    def __init__(self, seed):
        self.source = random.Random(seed)
        self.secret = self.source.randrange(1, crx3.N)
        self.public = self.wrap(crx3._multiply(self.secret, crx3.G))

    @staticmethod
    def wrap(point):
        point = b"\4" + point[0].to_bytes(32, "big") + point[1].to_bytes(32, "big")
        return der(0x30, der(0x30, crx3.ECDSA_P256) + der(0x03, b"\0" + point))

    def sign(self, digest):
        nonce = self.source.randrange(1, crx3.N)
        r = crx3._multiply(nonce, crx3.G)[0] % crx3.N
        s = pow(nonce, -1, crx3.N) * (int.from_bytes(digest, "big") + r * self.secret) % crx3.N
        return der(0x30, der_number(r) + der_number(s))


@functools.cache
def developer_key():
    return RsaKey("developer")


@functools.cache
def other_key():
    return RsaKey("other")


@functools.cache
def store_key():
    return EcdsaKey("store")


def make_zip(files):
    """`files`: name -> content, or (ZipInfo, content) pairs for unusual entries."""
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as target:
        for name, content in files.items() if isinstance(files, dict) else files:
            target.writestr(name, content)
    return archive.getvalue()


def make_crx(files, signers=None, crx_id=None, archive=None, extra_header=b""):
    """A CRX3 package, signed with `signers`. `files`: see make_zip(); a dict or list becomes JSON."""
    if archive is None:
        if isinstance(files, dict):
            files = {name: json.dumps(content) if isinstance(content, (dict, list)) else content
                     for name, content in files.items()}
        archive = make_zip(files)
    signers = [developer_key()] if signers is None else signers
    if crx_id is None:
        crx_id = hashlib.sha256((signers or [developer_key()])[0].public).digest()[:16]
    signed = protobuf(1, crx_id)
    digest = hashlib.sha256(b"CRX3 SignedData\0" + struct.pack("<I", len(signed)) + signed + archive).digest()
    header = extra_header
    for key in signers:
        header += protobuf(key.field, protobuf(1, key.public) + protobuf(2, key.sign(digest)))
    header += protobuf(10000, signed)
    return b"Cr24" + struct.pack("<II", 3, len(header)) + header + archive
