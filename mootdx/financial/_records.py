"""Shared decoders for TDX historical financial manifests and reports."""
import struct
from mmap import ACCESS_READ, mmap
from pathlib import PurePosixPath
from shutil import ReadError
from zipfile import ZipFile, is_zipfile

import numpy as np
import pandas as pd

_HEADER = struct.Struct('<hIHIII')
_ENTRY = struct.Struct('<6scI')


def parse_manifest(content):
    items = []
    for line in content.decode('utf-8').strip().split('\n'):
        fields = line.strip().split(',')
        items.append({'filename': fields[0], 'hash': fields[1], 'filesize': int(fields[2])})
    return items


def _archive_data(path, missing_dat):
    # As with unpack_archive, skip unsafe entries and verify each member's CRC.
    if not is_zipfile(path):
        raise ReadError(f'{path} is not a zip file')

    data = None
    with ZipFile(path) as archive:
        for name in archive.namelist():
            if name.startswith('/') or '..' in name or name.endswith('/'):
                continue
            with archive.open(name) as member:
                if name.endswith('.dat') and len(PurePosixPath(name).parts) == 1:
                    data = member.read()
                else:
                    while member.read(65536):
                        pass
    if data is None:
        raise missing_dat('no dat file found in zip archive')
    return data


def read_report(file, *, frame=False, missing_dat=Exception):
    # Downloaders may pass a write-only ZIP. Reopen it by name as before.
    if file.name.endswith('.zip'):
        return _decode(_archive_data(file.name, missing_dat), frame)
    try:
        data = mmap(file.fileno(), 0, access=ACCESS_READ)
    except (AttributeError, OSError, ValueError):
        # In-memory streams and empty files cannot be mapped.
        return _decode(file.read(), frame)
    with data:
        return _decode(data, frame)


def _decode(data, frame):
    _, date, count, _, size, _ = _HEADER.unpack_from(data)
    width = size // 4
    entries = []
    for i in range(count):
        code, _, offset = _ENTRY.unpack_from(data, _HEADER.size + i * _ENTRY.size)
        if offset + width * 4 > len(data):
            raise struct.error('incomplete financial record')
        entries.append((code.decode('utf-8'), offset))

    if not frame:
        unpack = struct.Struct(f'<{width}f').unpack_from
        return [(code, date) + unpack(data, offset) for code, offset in entries]
    if not count:
        return pd.DataFrame()

    # Offsets are absolute and may have gaps or be out of order. Widen float32
    # values to match the dtype of DataFrames built from Python float tuples.
    values = np.empty((count, width), dtype='float64')
    codes = []
    # struct.unpack accepts signaling NaNs without raising a floating-point error.
    with np.errstate(invalid='ignore'):
        for i, (code, offset) in enumerate(entries):
            codes.append(code)
            values[i] = np.frombuffer(data, '<f4', count=width, offset=offset)
    result = pd.DataFrame(values, index=pd.Index(codes, name='code'), copy=False)
    result.insert(0, 'report_date', date)
    return result
