# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Optional schema check of camt and pain files (working paper S11, D17):
the XSD files of one folder (not recursive) are loaded with a safe parser
(no network, no entities, no DTD), indexed by their targetNamespace and a
document is valid when it passes at least one schema of its namespace
(F1). Only reads; the files are never changed (D12). No Tryton imports."""
import os
from urllib.parse import unquote, urlparse

from lxml import etree

NOT_CHECKED = 'not_checked'
VALID = 'valid'
DEVIATION = 'deviation'

#: F6: messages per schema at the entry, characters at the entry, messages
#: in the run
MAX_PER_SCHEMA = 5
MAX_ENTRY = 2000
MAX_RUN = 20

#: codes of an unusable folder (F2)
NOT_ABSOLUTE = 'not_absolute'
MISSING = 'missing'
NOT_FOLDER = 'not_folder'
UNREADABLE = 'unreadable'
#: codes of an XSD that is not loaded (4.2)
SYNTAX = 'syntax'
NOT_SCHEMA = 'not_schema'
DTD = 'dtd'
OUTSIDE = 'outside'
INVALID = 'invalid'


class FolderError(OSError):
    "The folder of the option xsd_dir cannot be used"

    def __init__(self, code, folder):
        super().__init__(code, folder)
        self.code = code
        self.folder = folder


class _FolderResolver(etree.Resolver):
    """xs:include / xs:import only from the folder of the schemas; any other
    location (network, other folder) is refused and noted"""

    def __init__(self, folder):
        super().__init__()
        self.folder = os.path.realpath(folder)
        self.refused = []

    def _path(self, url):
        parsed = urlparse(url)
        if parsed.scheme in {'', 'file'} and not parsed.netloc:
            return os.path.realpath(unquote(parsed.path or url))
        if len(parsed.scheme) == 1:
            # Windows drive letter
            return os.path.realpath(url)
        return None

    def resolve(self, url, pubid, context):
        path = self._path(url or '')
        if (path is not None
                and os.path.dirname(path) == self.folder
                and os.path.isfile(path)):
            return self.resolve_filename(path, context)
        self.refused.append(url)
        return self.resolve_string('', context)


def _parser(resolver=None):
    parser = etree.XMLParser(
        resolve_entities=False, no_network=True, load_dtd=False,
        dtd_validation=False, huge_tree=False)
    if resolver is not None:
        parser.resolvers.add(resolver)
    return parser


class Schemas:
    """The schemas of the folder: by_namespace {namespace: [(file name,
    XMLSchema)]} sorted by file name, failed [(file name, code, detail)]"""

    def __init__(self, folder):
        self.folder = folder
        self.by_namespace = {}
        self.failed = []

    @property
    def count(self):
        return sum(len(s) for s in self.by_namespace.values())

    @property
    def namespaces(self):
        return sorted(self.by_namespace)


def load(folder):
    """Schemas of all *.xsd of the folder (not recursive); FolderError when
    the folder is not absolute, missing, not a folder or not readable. An
    XSD that cannot be loaded is noted in failed and ignored."""
    if not folder or not os.path.isabs(folder):
        raise FolderError(NOT_ABSOLUTE, folder)
    if not os.path.exists(folder):
        raise FolderError(MISSING, folder)
    if not os.path.isdir(folder):
        raise FolderError(NOT_FOLDER, folder)
    if not os.access(folder, os.R_OK | os.X_OK):
        raise FolderError(UNREADABLE, folder)
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        raise FolderError(UNREADABLE, folder)
    schemas = Schemas(folder)
    for name in names:
        path = os.path.join(folder, name)
        if (name.startswith('.') or not name.casefold().endswith('.xsd')
                or not os.path.isfile(path)):
            continue
        try:
            namespace, schema = _load(folder, path)
        except _LoadError as exception:
            schemas.failed.append((name, exception.code, exception.detail))
            continue
        schemas.by_namespace.setdefault(namespace, []).append((name, schema))
    return schemas


class _LoadError(ValueError):
    def __init__(self, code, detail=''):
        super().__init__(code, detail)
        self.code = code
        self.detail = detail


def _load(folder, path):
    resolver = _FolderResolver(folder)
    try:
        tree = etree.parse(path, _parser(resolver))
    except (etree.XMLSyntaxError, OSError) as exception:
        raise _LoadError(SYNTAX, str(exception))
    if tree.docinfo.doctype or tree.docinfo.internalDTD is not None:
        # entities and DTD are not allowed in a schema (no expansion, no
        # external access)
        raise _LoadError(DTD)
    root = tree.getroot()
    if (etree.QName(root).localname != 'schema'
            or etree.QName(root).namespace
            != 'http://www.w3.org/2001/XMLSchema'):
        raise _LoadError(NOT_SCHEMA, etree.QName(root).localname)
    try:
        schema = etree.XMLSchema(tree)
    except etree.XMLSchemaParseError as exception:
        if resolver.refused:
            raise _LoadError(OUTSIDE, ', '.join(resolver.refused))
        raise _LoadError(INVALID, str(exception))
    if resolver.refused:
        raise _LoadError(OUTSIDE, ', '.join(resolver.refused))
    return root.get('targetNamespace') or '', schema


class Result:
    """Result of one document: state (NOT_CHECKED, VALID, DEVIATION),
    namespace, schema (file name when valid), errors [(file name, [(line,
    message)])] with at most MAX_PER_SCHEMA messages per schema"""

    def __init__(self, state, namespace=None, schema=None, errors=None):
        self.state = state
        self.namespace = namespace
        self.schema = schema
        self.errors = errors or []


def validate(schemas, data):
    """Result of the document data against the schemas of its namespace
    (F1): VALID with the first schema it passes, DEVIATION when it passes
    none, NOT_CHECKED without schema for the namespace or when the data is
    not XML (the other checks report that)"""
    try:
        root = etree.fromstring(data, parser=_parser())
    except etree.XMLSyntaxError:
        return Result(NOT_CHECKED)
    namespace = etree.QName(root).namespace or ''
    candidates = schemas.by_namespace.get(namespace) if schemas else None
    if not candidates:
        return Result(NOT_CHECKED, namespace)
    errors = []
    tree = root.getroottree()
    for name, schema in candidates:
        if schema.validate(tree):
            return Result(VALID, namespace, schema=name)
        messages = [
            (e.line, e.message) for e in schema.error_log][:MAX_PER_SCHEMA]
        errors.append((name, messages))
    return Result(DEVIATION, namespace, errors=errors)


def truncate(text, limit=MAX_ENTRY):
    "F6: the text at the entry, at most limit characters"
    if text and len(text) > limit:
        return text[:limit - 1] + '…'
    return text
