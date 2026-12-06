# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""File functions of the exchange directories (working paper S03 ch. 4.2,
D6 (2), (3), N-11; S05 D6 (4)): listing, readiness, reading with checksum,
moving with a verified copy, writing the payment files into the staging
folder and renaming them into OUT_PAIN. No Tryton imports: the functions
are tested without database. Nothing here creates or deletes a folder (D5);
a file is removed only as own temporary copy, as unchanged original after
its verified copy or as own staging file of a rolled back hand-over."""
import fnmatch
import hashlib
import os
import re
import time

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None
try:
    import msvcrt
except ImportError:  # POSIX
    msvcrt = None

#: F4 (S03): fixed interval of the two measurements in seconds
MEASURE_INTERVAL = 2
#: D6 (2), F-CAMT-04: a file that is not well-formed becomes an error only
#: when it is older than this (seconds)
MALFORMED_AGE = 60 * 60

# Readiness (D6 (2))
READY = 'ready'
MISSING = 'missing'
EMPTY = 'empty'
TOO_YOUNG = 'too_young'
CHANGING = 'changing'
LOCKED = 'locked'
NOT_FILE = 'not_file'

# Results of move_verified (D6 (3))
MOVED = 'moved'
#: copied, the original changed in between and stays (warning)
ORIGINAL_KEPT = 'original_kept'
#: the source differs from the expected checksum: nothing copied
SOURCE_CHANGED = 'source_changed'
#: neither the source nor a verified copy exists
SOURCE_MISSING = 'source_missing'
#: the target exists with another content: choose another name
TARGET_EXISTS = 'target_exists'


# Results of rename_staged (D6 (4))
RENAMED = 'renamed'
#: the staging file is missing
STAGED_MISSING = 'staged_missing'
#: the staging file differs from the expected checksum: nothing renamed
STAGED_CHANGED = 'staged_changed'
#: own temporary name: .<name>.banking-<key>.tmp
_TEMP_NAME = re.compile(r'^\.(?P<name>.+)\.banking-(?P<key>\d+)\.tmp$')


class FileLocked(OSError):
    "The file cannot be opened exclusively (D6 (2))"


class CopyMismatch(OSError):
    "The copy differs in size or checksum from the data (D6 (3))"


def sleep(seconds):
    "Seam for the tests (second measurement)"
    time.sleep(seconds)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def patterns(value):
    "Patterns of camt_pattern, separated by spaces"
    return [p for p in (value or '').split() if p]


def matches(name, pattern_list):
    "fnmatch without regard to case (F-CAMT-03)"
    name = name.casefold()
    return any(fnmatch.fnmatchcase(name, p.casefold()) for p in pattern_list)


def list_files(folder, pattern_list):
    """Names of the files in folder that match one of the patterns: not
    recursive, without hidden files, sorted by name"""
    result = []
    with os.scandir(folder) as entries:
        for entry in entries:
            if entry.name.startswith('.'):
                continue
            try:
                if not entry.is_file(follow_symlinks=False):
                    continue
            except OSError:
                continue
            if matches(entry.name, pattern_list):
                result.append(entry.name)
    return sorted(result)


def measure(path):
    "(size, mtime_ns) of a regular file or the reason why there is none"
    try:
        stat = os.stat(path)
    except FileNotFoundError:
        return MISSING
    if not os.path.isfile(path):
        return NOT_FILE
    return (stat.st_size, stat.st_mtime_ns)


def first_check(measurement, min_age, now=None):
    """D6 (2) before the second measurement: size > 0, older than min_age;
    READY or the reason"""
    if isinstance(measurement, str):
        return measurement
    size, mtime_ns = measurement
    if size <= 0:
        return EMPTY
    now = time.time() if now is None else now
    if now - mtime_ns / 1e9 < (min_age or 0):
        return TOO_YOUNG
    return READY


def second_check(first, second):
    "D6 (2): size and modification time equal at both measurements"
    if isinstance(second, str):
        return second
    if first != second:
        return CHANGING
    return READY


def age(measurement, now=None):
    "Age of the file in seconds"
    now = time.time() if now is None else now
    return now - measurement[1] / 1e9


def _lock(file_):
    "Non-blocking exclusive lock (F-CAMT-04): flock or msvcrt.locking"
    if fcntl is not None:
        try:
            fcntl.flock(file_.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise FileLocked(file_.name)
        return
    if msvcrt is not None:
        try:
            msvcrt.locking(file_.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise FileLocked(file_.name)


def _unlock(file_):
    if fcntl is not None:
        fcntl.flock(file_.fileno(), fcntl.LOCK_UN)
    elif msvcrt is not None:
        file_.seek(0)
        msvcrt.locking(file_.fileno(), msvcrt.LK_UNLCK, 1)


def read_exclusive(path):
    """Content of the file, read once while it is locked exclusively;
    FileNotFoundError when it is missing, FileLocked when another process
    holds a lock"""
    with open(path, 'rb') as file_:
        _lock(file_)
        try:
            return file_.read()
        finally:
            _unlock(file_)


def read(path):
    "Content of the file (for comparisons)"
    with open(path, 'rb') as file_:
        return file_.read()


def unique_name(folder, name, reserved=()):
    """name or name_1.ext, name_2.ext … that neither exists in folder nor is
    reserved (F-CAMT-17: never overwrite); comparison without case"""
    reserved = {r.casefold() for r in reserved}
    stem, ext = os.path.splitext(name)
    candidate = name
    counter = 0
    while (candidate.casefold() in reserved
            or os.path.lexists(os.path.join(folder, candidate))):
        counter += 1
        candidate = '%s_%s%s' % (stem, counter, ext)
    return candidate


def temp_name(name, key):
    "Own temporary name of a copy in the target folder (hidden, D6 (3))"
    return '.%s.banking-%s.tmp' % (name, key)


def _fsync_folder(folder):
    "Make the rename durable (POSIX); not possible on Windows"
    if os.name != 'posix':
        return
    try:
        fd = os.open(folder, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _write_copy(path, data):
    with open(path, 'xb') as file_:
        file_.write(data)
        file_.flush()
        os.fsync(file_.fileno())
    copied = read(path)
    if len(copied) != len(data) or sha256(copied) != sha256(data):
        raise CopyMismatch(path)


def move_verified(source, folder, name, key, expected=None):
    """Move source into folder under name with a verified copy (D6 (3)):
    copy under an own temporary name, fsync, check size and SHA-256,
    rename; remove the original only if it is unchanged. Repeatable after
    an abort (N-11): an own temporary copy is removed first; a target with
    the same content counts as done.

    expected: SHA-256 the source must have (imported file); otherwise the
    content read now. Returns (result, sha256 of the moved content)."""
    target = os.path.join(folder, name)
    temp = os.path.join(folder, temp_name(name, key))
    try:
        data = read(source)
    except FileNotFoundError:
        data = None
    if data is not None and expected and sha256(data) != expected:
        return SOURCE_CHANGED, sha256(data)
    checksum = sha256(data) if data is not None else expected
    if os.path.lexists(target):
        if checksum is None or sha256(read(target)) != checksum:
            return TARGET_EXISTS, checksum
        # copy already done (restart): only the original is left
    elif data is None:
        if os.path.lexists(temp):
            os.remove(temp)
        return SOURCE_MISSING, checksum
    else:
        if os.path.lexists(temp):
            # own temporary copy of an aborted run
            os.remove(temp)
        try:
            _write_copy(temp, data)
            if os.path.lexists(target):
                raise FileExistsError(target)
            os.rename(temp, target)
        except BaseException:
            if os.path.lexists(temp):
                os.remove(temp)
            raise
        _fsync_folder(folder)
    if data is None:
        return MOVED, checksum
    try:
        current = read(source)
    except FileNotFoundError:
        return MOVED, checksum
    if sha256(current) != checksum:
        return ORIGINAL_KEPT, checksum
    os.remove(source)
    return MOVED, checksum


# Payment files (S05, D6 (4), D12)

def parse_temp_name(name):
    "(name, key) of an own temporary name, otherwise None"
    match = _TEMP_NAME.match(name)
    if not match:
        return None
    return match.group('name'), int(match.group('key'))


def staged_files(folder):
    """[(file name, key, temporary name)] of the own files in the staging
    folder"""
    result = []
    for entry in sorted(os.listdir(folder)):
        parsed = parse_temp_name(entry)
        if parsed and os.path.isfile(os.path.join(folder, entry)):
            result.append((parsed[0], parsed[1], entry))
    return result


def write_staged(folder, name, key, data):
    """D6 (4), D12: write exactly data under the own temporary name into
    the staging folder, flush and fsync the file and the folder, read it
    back and compare size and SHA-256; an own temporary file of an aborted
    hand-over is replaced, nothing else is overwritten. Returns the
    path."""
    path = os.path.join(folder, temp_name(name, key))
    if os.path.lexists(path):
        os.remove(path)
    try:
        _write_copy(path, data)
    except BaseException:
        if os.path.lexists(path):
            os.remove(path)
        raise
    _fsync_folder(folder)
    return path


def remove_staged(folder, name, key):
    """Remove the own staging file (rollback of the hand-over); True when
    there was one"""
    path = os.path.join(folder, temp_name(name, key))
    if os.path.lexists(path):
        os.remove(path)
        _fsync_folder(folder)
        return True
    return False


def staged_temp(folder, key):
    "Temporary name of the own staging file of key, otherwise None"
    for _, other, temp in staged_files(folder):
        if other == key:
            return temp
    return None


def rename_staged(staging, temp, target_folder, name, expected):
    """D6 (4): rename the own staging file temp to name in the target
    folder (OUT_PAIN) after the commit, never overwriting an existing file;
    the content must have the SHA-256 expected (N-11: checked again before
    every rename). Returns RENAMED, TARGET_EXISTS, STAGED_MISSING or
    STAGED_CHANGED; the file in the target folder is not touched
    afterwards."""
    source = os.path.join(staging, temp) if temp else None
    target = os.path.join(target_folder, name)
    try:
        if source is None:
            raise FileNotFoundError(name)
        data = read(source)
    except FileNotFoundError:
        return STAGED_MISSING
    if sha256(data) != expected:
        return STAGED_CHANGED
    if os.path.lexists(target):
        return TARGET_EXISTS
    # on Windows rename refuses an existing target; on POSIX the check above
    # runs under the lock of the directory (D6)
    os.rename(source, target)
    _fsync_folder(target_folder)
    _fsync_folder(staging)
    return RENAMED
