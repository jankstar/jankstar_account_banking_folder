# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Path functions of the exchange directories (working paper S02 ch. 4.2,
D5): relative paths in the database, resolved below the configured root.
No Tryton imports: the functions are tested without database."""
import os
import re

# Reasons of an invalid relative path (F-CONF-01)
ABSOLUTE = 'absolute'
DRIVE = 'drive'
UNC = 'unc'
PARENT = 'parent'
CURRENT = 'current'
EMPTY_PART = 'empty_part'
# Reasons of an invalid resolution (F-CONF-08)
ROOT_INVALID = 'root_invalid'
OUTSIDE_ROOT = 'outside_root'
# Findings of a folder (F-CONF-09)
MISSING = 'missing'
NOT_DIRECTORY = 'not_directory'
NO_ACCESS = 'no_access'

_DRIVE = re.compile(r'^[A-Za-z]:')
_DRIVE_ROOT = re.compile(r'^[A-Za-z]:[\\/]')
_UNC_ROOT = re.compile(r'^(\\\\|//)[^\\/]+[\\/][^\\/]+')


class PathError(ValueError):
    "Invalid path; code is one of the reasons above"

    def __init__(self, code, path):
        super().__init__(code, path)
        self.code = code
        self.path = path


def clean(path):
    """Path as stored: separator "/" ("\\" is converted), without trailing
    separator; empty is None"""
    if not path:
        return None
    path = path.replace('\\', '/')
    if path.strip('/'):
        path = path.rstrip('/')
    return path


def check_relative(path):
    """Raise PathError unless path is relative (F-CONF-01): no leading
    separator, no drive, no UNC, no "..", no ".", no empty parts"""
    path = clean(path)
    if path is None:
        raise PathError(EMPTY_PART, path)
    if path.startswith('//'):
        raise PathError(UNC, path)
    if path.startswith('/'):
        raise PathError(ABSOLUTE, path)
    if _DRIVE.match(path):
        raise PathError(DRIVE, path)
    for part in path.split('/'):
        if not part:
            raise PathError(EMPTY_PART, path)
        if part == '..':
            raise PathError(PARENT, path)
        if part == '.':
            raise PathError(CURRENT, path)
    return path


def normalize(path):
    """Form for comparisons (F-CONF-05): separator "/", without trailing
    separator, case-insensitive"""
    path = clean(path)
    return path.casefold() if path is not None else None


def nested(path, other):
    "True if both paths are equal or one lies in the other (F-CONF-05)"
    path, other = normalize(path), normalize(other)
    if path is None or other is None:
        return False
    return (path == other
        or other.startswith(path + '/')
        or path.startswith(other + '/'))


def is_absolute_root(root):
    "Syntax of the root: absolute POSIX path, drive or UNC path (N-06)"
    if not root:
        return False
    return bool(
        _UNC_ROOT.match(root)
        or _DRIVE_ROOT.match(root)
        or (root.startswith('/') and not root.startswith('//')))


def resolve(root, path):
    """Absolute path of the relative path below the root (F-CONF-08):
    symbolic links are resolved; the result must lie below the resolved
    root, otherwise PathError"""
    path = check_relative(path)
    if not is_absolute_root(root) or not os.path.isabs(root):
        raise PathError(ROOT_INVALID, root)
    real_root = os.path.realpath(root)
    target = os.path.realpath(os.path.join(real_root, *path.split('/')))
    if os.path.normcase(target) == os.path.normcase(real_root):
        raise PathError(OUTSIDE_ROOT, path)
    try:
        common = os.path.commonpath([real_root, target])
    except ValueError:
        # different drives on Windows
        raise PathError(OUTSIDE_ROOT, path)
    if os.path.normcase(common) != os.path.normcase(real_root):
        raise PathError(OUTSIDE_ROOT, path)
    return target


def check_folder(path, read=False):
    """Findings of an absolute folder path (F-CONF-09) without creating,
    writing or deleting anything: exists, is a folder, access of the
    operating system (always write; read when asked)"""
    if not os.path.exists(path):
        return [MISSING]
    if not os.path.isdir(path):
        return [NOT_DIRECTORY]
    mode = os.W_OK | os.X_OK
    if read:
        mode |= os.R_OK
    if not os.access(path, mode):
        return [NO_ACCESS]
    return []


def device(path):
    "Device of the path (st_dev)"
    return os.stat(path).st_dev


def same_device(path, other):
    """True if both paths are on the same device, i.e. a rename between them
    is atomic (D5, D6)"""
    return device(path) == device(other)


#: S14 (F3): at most this many suggestions of the value help
MAX_SUBFOLDERS = 50


def subfolders(root, prefix, limit=MAX_SUBFOLDERS):
    """S14: value help of the folder fields. For the typed relative prefix
    (e.g. "banking/Com") the subfolders of its parent folder ("banking")
    whose name begins with the started name ("Com"), as full relative paths
    with "/"; only folders, not hidden ones (name beginning with "."), one
    level, sorted, at most limit. Every candidate is resolved below the
    root (F-CONF-08), so symbolic links out of the root are left out. Only
    reads the folder list; an invalid prefix or root and any error while
    reading give an empty list."""
    text = (prefix or '').replace('\\', '/')
    if text.startswith('/') or _DRIVE.match(text):
        return []
    parent, _, start = text.rpartition('/')
    parent = parent.rstrip('/')
    try:
        if parent:
            folder = resolve(root, parent)
        elif is_absolute_root(root) and os.path.isabs(root):
            folder = os.path.realpath(root)
        else:
            return []
        names = os.listdir(folder)
    except (PathError, OSError):
        return []
    start = os.path.normcase(start)
    result = []
    for name in sorted(names, key=lambda n: (n.casefold(), n)):
        if name.startswith('.') or not os.path.normcase(name).startswith(
                start):
            continue
        relative = '%s/%s' % (parent, name) if parent else name
        try:
            target = resolve(root, relative)
        except PathError:
            continue
        if not os.path.isdir(target):
            continue
        result.append(relative)
        if len(result) >= limit:
            break
    return result
