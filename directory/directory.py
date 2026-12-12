# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
import datetime
import logging

from trytond.exceptions import UserError
from trytond.i18n import gettext
from trytond.model import ModelSQL, ModelView, fields
from trytond.model.exceptions import AccessError, ValidationError
from trytond.pool import Pool, PoolMeta
from trytond.pyson import Bool, Eval
from trytond.transaction import Transaction, without_check_access
from trytond.wizard import Button, StateTransition, StateView, Wizard

from ..core import config, paths, process
from ..core.history import HistoryMixin
from ..log.run import CHECK_RECOVERY_AGE

logger = logging.getLogger('trytond.modules.account_banking_folder')

#: All folder fields of a directory (F-CONF-05)
PATH_FIELDS = [
    'camt_path', 'camt_archive_path', 'camt_error_path',
    'pain_path', 'pain_staging_path',
    ]
#: Folder fields per direction; IN_CAMT is read and written, the others
#: only written (F-CONF-09)
CAMT_PATH_FIELDS = ['camt_path', 'camt_archive_path', 'camt_error_path']
PAIN_PATH_FIELDS = ['pain_path', 'pain_staging_path']
READ_PATH_FIELDS = {'camt_path'}
#: Fields set only by the buttons Archive and Reactivate (D7)
ARCHIVE_FIELDS = ['active', 'archived_at', 'archived_by', 'archive_reason']
#: Context key of the directory for the changes of its relations (F14);
#: keys with "_" are removed from the context of a client call
RELATION_CONTEXT = '_banking_directory_relation'
#: Context key of copy(): the copy is created archived (S02.2)
COPY_CONTEXT = '_banking_directory_copy'

_CAMT_STATES = {
    'required': Bool(Eval('camt_import')),
    'invisible': ~Eval('camt_import'),
    }
_PAIN_STATES = {
    'required': Bool(Eval('pain_export')),
    'invisible': ~Eval('pain_export'),
    }
_PATH_REASONS = {
    paths.ABSOLUTE: 'msg_path_absolute',
    paths.DRIVE: 'msg_path_drive',
    paths.UNC: 'msg_path_unc',
    paths.PARENT: 'msg_path_parent',
    paths.CURRENT: 'msg_path_current',
    paths.EMPTY_PART: 'msg_path_empty_part',
    }
_FINDINGS = {
    paths.MISSING: 'msg_check_missing',
    paths.NOT_DIRECTORY: 'msg_check_not_directory',
    paths.OUTSIDE_ROOT: 'msg_check_outside_root',
    paths.ROOT_INVALID: 'msg_check_outside_root',
    }


def _external():
    "True for a client call with access check"
    transaction = Transaction()
    return bool(transaction.user and transaction.check_access)


class Directory(HistoryMixin, ModelSQL, ModelView):
    __name__ = 'banking.folder'
    __string__ = "Exchange Folder"

    name = fields.Char("Name", required=True)
    active = fields.Boolean(
        "Active", readonly=True,
        help="Changed only with the buttons Archive and Reactivate.")
    companies = fields.Many2Many(
        'banking.folder-company.company', 'directory', 'company',
        "Companies", required=True,
        help="The companies whose bank files are exchanged through this "
        "exchange folder.")
    company_parties = fields.Function(fields.Many2Many(
            'party.party', None, None, "Company Parties"),
        'on_change_with_company_parties')
    bank_accounts = fields.Many2Many(
        'banking.folder-bank.account', 'directory', 'bank_account',
        "Bank Accounts",
        domain=[
            ('owners', 'in', Eval('company_parties', [])),
            ],
        help="Limit the exchange folder to these bank accounts of the "
        "companies.\n"
        "Leave empty for all bank accounts of the companies.")

    archived_at = fields.DateTime("Archived at", readonly=True)
    archived_by = fields.Many2One('res.user', "Archived by", readonly=True)
    archive_reason = fields.Text("Archive Reason", readonly=True)

    camt_import = fields.Boolean("Import Statements")
    camt_path = fields.Char(
        "Statement Folder (IN_CAMT)", states=_CAMT_STATES,
        help="Folder where the banking software puts the statements, "
        "relative to the root of the exchange folders.")
    camt_archive_path = fields.Char(
        "Statement Archive Folder", states=_CAMT_STATES,
        help="Folder of Tryton for the imported and ignored files, relative "
        "to the root; not inside the folders of the banking software.")
    camt_error_path = fields.Char(
        "Statement Error Folder", states=_CAMT_STATES,
        help="Folder of Tryton for duplicates and erroneous files, relative "
        "to the root; not inside the folders of the banking software.")
    camt_pattern = fields.Char(
        "File Pattern", states=_CAMT_STATES,
        help="Patterns of the statement files, separated by spaces.")
    camt_052 = fields.Boolean(
        "Intraday (camt.052)", states={
            'invisible': ~Eval('camt_import'),
            })
    camt_053 = fields.Boolean(
        "Statement (camt.053)", states={
            'invisible': ~Eval('camt_import'),
            })
    camt_054 = fields.Boolean(
        "Debit/Credit Notification (camt.054)", states={
            'invisible': ~Eval('camt_import'),
            })
    camt_min_age = fields.Integer(
        "Minimum Age", states=_CAMT_STATES,
        help="Minimum age of a file in seconds before it is imported.")
    # S03 (D8 (4), (5), (7))
    camt_auto_import = fields.Boolean(
        "Import Automatically", states={
            'invisible': ~Eval('camt_import'),
            },
        help="The cron imports a file after its successful assignment.")
    camt_archive_days = fields.Integer(
        "Days until Archiving", states=_CAMT_STATES,
        help="Imported statement files are archived automatically after "
        "this number of days.")
    camt_dup_stmt_id = fields.Boolean(
        "Statement ID", states={
            'invisible': ~Eval('camt_import'),
            },
        help="Duplicate check: compare the statement identification "
        "(Stmt/Id).")
    camt_dup_sequence = fields.Boolean(
        "Electronic Sequence Number", states={
            'invisible': ~Eval('camt_import'),
            },
        help="Duplicate check: compare the electronic sequence number "
        "(Stmt/ElctrncSeqNb).")
    camt_dup_to_date = fields.Boolean(
        "To Date", states={
            'invisible': ~Eval('camt_import'),
            },
        help="Duplicate check: compare the date of Stmt/FrToDt/ToDtTm.")

    pain_export = fields.Boolean("Export Payments")
    pain_path = fields.Char(
        "Payment Folder (OUT_PAIN)", states=_PAIN_STATES,
        help="Folder where the banking software picks up the payment files, "
        "relative to the root of the exchange folders.")
    pain_staging_path = fields.Char(
        "Payment Staging Folder", states=_PAIN_STATES,
        help="Folder of Tryton where the payment files are written before "
        "they are exported, relative to the root; on the same share as "
        "the payment folder, not inside the folders of the banking "
        "software.")
    pain_export_since = fields.DateTime(
        "Export Since", states=_PAIN_STATES,
        help="Only messages created from this time on are prepared and "
        "exported.")
    # S05 (D9 (4), (8), (10))
    pain_auto_export = fields.Boolean(
        "Export Automatically", states={
            'invisible': ~Eval('pain_export'),
            },
        help="The cron exports the payment files that are ready to export.")
    pain_software_deletes = fields.Boolean(
        "Banking Software Deletes Picked up Files", states={
            'invisible': ~Eval('pain_export'),
            },
        help="The banking software removes a payment file from the payment "
        "folder after its import; then the pickup is recognized "
        "automatically. Otherwise it is confirmed by hand.")
    pain_pickup_days = fields.Integer(
        "Days until Pickup Warning", states={
            'required': Bool(Eval('pain_export')),
            'invisible': ~Eval('pain_export') | ~Eval('pain_software_deletes'),
            },
        help="An exported payment file still in the payment folder after "
        "this number of days gives a warning.")
    pain_archive_days = fields.Integer(
        "Days until Archiving", states=_PAIN_STATES,
        help="Payment files picked up are archived automatically "
        "after this number of days.")

    root = fields.Function(fields.Char("Root"), 'get_root')
    exchange_enabled = fields.Function(
        fields.Boolean(
            "File Exchange",
            help="On when the file exchange is switched on in the server "
            "configuration and the root is valid; otherwise the module only "
            "shows the data (display mode)."),
        'get_exchange_enabled')
    exchange_notice = fields.Function(
        fields.Char(
            "Display Mode", states={
                'invisible': Bool(Eval('exchange_enabled')),
                }),
        'get_exchange_enabled')

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls._order.insert(0, ('name', 'ASC'))
        cls._buttons.update({
                'check_directories': {
                    # S08 F9: display mode without the button
                    'invisible': (~Eval('active')
                        | ~Eval('exchange_enabled', False)),
                    'depends': ['active', 'exchange_enabled'],
                    },
                'archive': {
                    'invisible': ~Eval('active'),
                    'depends': ['active'],
                    },
                'reactivate': {
                    'invisible': Bool(Eval('active')),
                    'depends': ['active'],
                    },
                })

    @staticmethod
    def default_active():
        return True

    @staticmethod
    def default_companies():
        company = Transaction().context.get('company')
        return [company] if company is not None else []

    @staticmethod
    def default_camt_import():
        return True

    @staticmethod
    def default_camt_pattern():
        return '*.xml'

    @staticmethod
    def default_camt_052():
        return False

    @staticmethod
    def default_camt_053():
        return True

    @staticmethod
    def default_camt_054():
        return False

    @staticmethod
    def default_camt_min_age():
        return 30

    @staticmethod
    def default_camt_auto_import():
        return False

    @staticmethod
    def default_camt_archive_days():
        return 30

    @staticmethod
    def default_camt_dup_stmt_id():
        return True

    @staticmethod
    def default_camt_dup_sequence():
        return True

    @staticmethod
    def default_camt_dup_to_date():
        return True

    @staticmethod
    def default_pain_export():
        return True

    @staticmethod
    def default_pain_export_since():
        return datetime.datetime.now()

    @staticmethod
    def default_pain_auto_export():
        return False

    @staticmethod
    def default_pain_software_deletes():
        return False

    @staticmethod
    def default_pain_pickup_days():
        return 1

    @staticmethod
    def default_pain_archive_days():
        return 30

    @fields.depends('companies')
    def on_change_with_company_parties(self, name=None):
        return [c.party.id for c in (self.companies or []) if c.party]

    @classmethod
    def get_root(cls, directories, name):
        try:
            value = config.root()
        except UserError:
            value = gettext('account_banking_folder.msg_root_not_configured')
        return {d.id: value for d in directories}

    @classmethod
    def get_exchange_enabled(cls, directories, names):
        """exchange_enabled: exchange on and root valid (F-CONF-08);
        exchange_notice: the reason of the display mode (S08 F9)"""
        try:
            config.check_access()
        except UserError as exception:
            enabled, notice = False, exception.message
        else:
            enabled, notice = True, None
        result = {}
        if 'exchange_enabled' in names:
            result['exchange_enabled'] = {d.id: enabled for d in directories}
        if 'exchange_notice' in names:
            result['exchange_notice'] = {d.id: notice for d in directories}
        return result

    # S14: value help of the folder fields

    @classmethod
    def folder_suggestions(cls, prefix):
        """Subfolders below the root for the typed prefix (paths.subfolders);
        an empty list in display mode (F2, D10), without write access to the
        exchange folders (F5) and on any error, without message; no run
        (F7), folders used elsewhere are not left out (F4)"""
        pool = Pool()
        ModelAccess = pool.get('ir.model.access')
        if not ModelAccess.check(cls.__name__, 'write', raise_exception=False):
            return []
        try:
            root = config.check_access()
        except UserError:
            return []
        try:
            return paths.subfolders(root, prefix)
        except Exception:
            logger.debug("value help of the folders failed", exc_info=True)
            return []

    @fields.depends('camt_path')
    def autocomplete_camt_path(self):
        return self.folder_suggestions(self.camt_path)

    @fields.depends('camt_archive_path')
    def autocomplete_camt_archive_path(self):
        return self.folder_suggestions(self.camt_archive_path)

    @fields.depends('camt_error_path')
    def autocomplete_camt_error_path(self):
        return self.folder_suggestions(self.camt_error_path)

    @fields.depends('pain_path')
    def autocomplete_pain_path(self):
        return self.folder_suggestions(self.pain_path)

    @fields.depends('pain_staging_path')
    def autocomplete_pain_staging_path(self):
        return self.folder_suggestions(self.pain_staging_path)

    # Paths: "\" -> "/", without trailing separator (F-CONF-01)

    @classmethod
    def preprocess_values(cls, mode, values):
        values = super().preprocess_values(mode, values)
        for name in PATH_FIELDS:
            if name in values:
                values[name] = paths.clean(values[name])
        if mode == 'create' and Transaction().context.get(COPY_CONTEXT):
            # S02.2: the archive fields are readonly, so the server sets
            # them here and not as values of the copy (S10)
            values['active'] = False
            values['archived_at'] = datetime.datetime.now()
            values['archived_by'] = Transaction().user
            values['archive_reason'] = gettext(
                'account_banking_folder.msg_directory_copy_reason',
                directory=values['name'])
        return values

    # Validation (working paper S02 ch. 4.2)

    @classmethod
    def validate(cls, directories):
        super().validate(directories)
        with without_check_access():
            directories = cls.browse(directories)
            for directory in directories:
                directory.check_direction()
                directory.check_camt_min_age()
                directory.check_camt_archive_days()
                directory.check_pain_days()
                directory.check_duplicate_features()
                directory.check_relative_paths()
                directory.check_own_paths()
                directory.check_bank_account_companies()
            active = [d for d in directories if d.active]
            if active:
                others = cls.search([
                        ('id', 'not in', [d.id for d in active]),
                        ('active', '=', True),
                        ])
                # folders first: the most useful finding for a copy (S02.2)
                cls.check_other_paths(active, others)
                cls.check_generic(active, others)
                cls.check_bank_accounts(active, others)

    def check_direction(self):
        "At least one direction"
        if not self.camt_import and not self.pain_export:
            raise ValidationError(gettext(
                    'account_banking_folder.msg_directory_direction',
                    directory=self.rec_name))

    def check_camt_min_age(self):
        "Minimum age not negative"
        if self.camt_min_age is not None and self.camt_min_age < 0:
            raise ValidationError(gettext(
                    'account_banking_folder.msg_directory_camt_min_age'))

    def check_camt_archive_days(self):
        "S03 (4.4): days until archiving not negative"
        if self.camt_archive_days is not None and self.camt_archive_days < 0:
            raise ValidationError(gettext(
                    'account_banking_folder.msg_directory_camt_archive_days',
                    directory=self.rec_name))

    def check_pain_days(self):
        "S05 (4.6): days until the pickup warning and archiving not negative"
        for name in ['pain_pickup_days', 'pain_archive_days']:
            value = getattr(self, name)
            if value is not None and value < 0:
                raise ValidationError(gettext(
                        'account_banking_folder.msg_directory_pain_days',
                        directory=self.rec_name,
                        field=self._field_string(name)))

    def check_duplicate_features(self):
        "S03 (4.4, D8 (5)): at least one feature of the duplicate check"
        if (self.camt_import
                and not (self.camt_dup_stmt_id or self.camt_dup_sequence
                    or self.camt_dup_to_date)):
            raise ValidationError(gettext(
                    'account_banking_folder.msg_directory_duplicate_features',
                    directory=self.rec_name))

    def _path_items(self):
        "Set folder fields of the active directions"
        names = []
        if self.camt_import:
            names.extend(CAMT_PATH_FIELDS)
        if self.pain_export:
            names.extend(PAIN_PATH_FIELDS)
        return [(n, getattr(self, n)) for n in names if getattr(self, n)]

    def _field_string(self, name):
        return self.__class__.fields_get([name])[name]['string']

    def check_relative_paths(self):
        "F-CONF-01: all paths relative to the root"
        for name in PATH_FIELDS:
            path = getattr(self, name)
            if not path:
                continue
            try:
                paths.check_relative(path)
            except paths.PathError as exception:
                raise ValidationError(gettext(
                        'account_banking_folder.'
                        + _PATH_REASONS[exception.code],
                        path=path,
                        field=self._field_string(name),
                        directory=self.rec_name))

    def check_own_paths(self):
        "F-CONF-05 within the directory"
        items = self._path_items()
        for i, (name, path) in enumerate(items):
            for other_name, other_path in items[i + 1:]:
                if paths.nested(path, other_path):
                    raise ValidationError(gettext(
                            'account_banking_folder.msg_directory_path_nested',
                            directory=self.rec_name,
                            path=path, field=self._field_string(name),
                            other_path=other_path,
                            other_field=self._field_string(other_name)))

    @classmethod
    def check_other_paths(cls, directories, others):
        "F-CONF-05 over all active directories"
        checked = list(others)
        for directory in directories:
            for other in checked:
                for name, path in directory._path_items():
                    for other_name, other_path in other._path_items():
                        if paths.nested(path, other_path):
                            raise ValidationError(gettext(
                                    'account_banking_folder'
                                    '.msg_directory_path_other',
                                    directory=directory.rec_name,
                                    path=path,
                                    field=directory._field_string(name),
                                    other=other.rec_name,
                                    other_path=other_path,
                                    other_field=other._field_string(
                                        other_name)))
            checked.append(directory)

    @classmethod
    def check_generic(cls, directories, others):
        "F-CONF-02: per company at most one active directory without accounts"
        generic = {}
        for directory in list(others) + list(directories):
            if directory.bank_accounts:
                continue
            for company in directory.companies:
                generic.setdefault(company, []).append(directory)
        for directory in directories:
            if directory.bank_accounts:
                continue
            for company in directory.companies:
                for other in generic[company]:
                    if other != directory:
                        raise ValidationError(gettext(
                                'account_banking_folder.msg_directory_generic',
                                directory=directory.rec_name,
                                company=company.rec_name,
                                other=other.rec_name))

    @classmethod
    def check_bank_accounts(cls, directories, others):
        "F-CONF-03: a bank account in only one active directory"
        owner = {}
        for directory in list(others) + list(directories):
            for account in directory.bank_accounts:
                owner.setdefault(account, []).append(directory)
        for directory in directories:
            for account in directory.bank_accounts:
                for other in owner[account]:
                    if other != directory:
                        raise ValidationError(gettext(
                                'account_banking_folder'
                                '.msg_directory_bank_account_unique',
                                directory=directory.rec_name,
                                account=account.rec_name,
                                other=other.rec_name))

    def check_bank_account_companies(self):
        "F-CONF-06: the bank accounts belong to a company of the directory"
        parties = {c.party for c in self.companies}
        for account in self.bank_accounts:
            if not parties.intersection(account.owners):
                raise ValidationError(gettext(
                        'account_banking_folder'
                        '.msg_directory_bank_account_company',
                        directory=self.rec_name,
                        account=account.rec_name))

    # Changes (F-CONF-07, D7, F14)

    @classmethod
    def check_companies_access(cls, directories):
        """F-CONF-07: only a user of all companies of the directory may
        change it; only for client calls"""
        if not _external():
            return
        pool = Pool()
        User = pool.get('res.user')
        with without_check_access():
            user = User(Transaction().user)
            allowed = {c.id for c in user.companies}
            for directory in cls.browse(directories):
                if not {c.id for c in directory.companies} <= allowed:
                    raise AccessError(gettext(
                            'account_banking_folder'
                            '.msg_directory_company_access',
                            directory=directory.rec_name))

    @classmethod
    def _check_archive_values(cls, values):
        "D7: the archive fields only through the buttons"
        if _external() and any(n in values for n in ARCHIVE_FIELDS):
            raise AccessError(gettext(
                    'account_banking_folder.msg_directory_archive_fields'))

    @classmethod
    def create(cls, vlist):
        if _external() and not Transaction().context.get(COPY_CONTEXT):
            for values in vlist:
                if (values.get('active', True) is not True
                        or any(values.get(n) for n in ARCHIVE_FIELDS[1:])):
                    raise AccessError(gettext(
                            'account_banking_folder'
                            '.msg_directory_archive_fields'))
        with Transaction().set_context(**{RELATION_CONTEXT: True}):
            directories = super().create(vlist)
        cls.check_companies_access(directories)
        return directories

    @classmethod
    def write(cls, *args):
        actions = iter(args)
        all_directories = []
        for directories, values in zip(actions, actions):
            cls._check_archive_values(values)
            all_directories.extend(directories)
        cls.check_companies_access(all_directories)
        with Transaction().set_context(**{RELATION_CONTEXT: True}):
            super().write(*args)
        cls.check_companies_access(all_directories)

    @classmethod
    def delete(cls, directories):
        "D7: never delete, archive"
        if directories:
            raise AccessError(gettext(
                    'account_banking_folder.msg_directory_delete'))
        super().delete(directories)

    @classmethod
    def copy(cls, directories, default=None):
        """S02.2 (variant a): the copy is created archived with the reason
        "Copy of <name>" (preprocess_values); the archive fields of the
        original are not taken over. It becomes active only with
        Reactivate (F-CONF-02, -03, -05);
        F-CONF-07 applies to the creation as before"""
        default = default.copy() if default is not None else {}
        # readonly fields may only be copied with their default value
        default['active'] = cls.default_active()
        for name in ARCHIVE_FIELDS[1:]:
            default[name] = None
        # the protection of the start of operation from the copy on
        default['pain_export_since'] = datetime.datetime.now()
        with Transaction().set_context(**{COPY_CONTEXT: True}):
            return super().copy(directories, default=default)

    def _write_internal(self, values):
        "Change of the server code, logged in ir.model.log"
        with without_check_access(), \
                Transaction().set_context(_log=True):
            self.__class__.write([self], values)

    # Buttons

    @classmethod
    @ModelView.button_action('account_banking_folder.wizard_directory_check')
    def check_directories(cls, directories):
        """Opens the dialog Check Folders (S08 F10); in display mode
        the call ends with the message (F9)"""
        pool = Pool()
        Run = pool.get('banking.run')
        Run.check_exchange()

    @classmethod
    def check_folders(cls, directories, trigger='button'):
        """Check the folders (F-CONF-08, F-CONF-09); nothing is created,
        written or deleted (F-CONF-04, D5). One run per directory with a
        step per folder (S08 ch. 4.4, L2); display mode: UserError before
        the first run (F9). Returns per directory (directory, run id,
        findings)"""
        pool = Pool()
        Run = pool.get('banking.run')
        root = Run.check_exchange()
        xsd_lines = cls.xsd_check_lines()
        result = []
        for directory in directories:
            # S08.1: no lock; recovery only of runs older than the delay
            with Run.recording('directories', 'check_directories', trigger,
                    directory=directory,
                    recover_age=CHECK_RECOVERY_AGE) as recorder:
                findings = directory.folder_findings(root)
                failed = 0
                for name, path, finding in findings:
                    recorder.count(total=1, done=0 if finding else 1)
                    if finding:
                        failed += 1
                    recorder.step(
                        directory._check_line(name, path, finding),
                        'error' if finding else 'info')
                # S11 (F7): the XSD folder, only read
                for text, level in xsd_lines:
                    recorder.step(text, level)
                recorder.finish(gettext(
                        'account_banking_folder.msg_check_summary',
                        count=len(findings), failed=failed))
            result.append((directory, recorder.run_id, findings))
        return result

    @classmethod
    def xsd_check_lines(cls):
        """S11 (F7): [(text, level)] about the folder of the option xsd_dir:
        readable, number of schemas, namespaces, XSD files not loaded;
        nothing is locked or written"""
        folder = config.xsd_dir()
        if folder is None:
            return [(
                    gettext('account_banking_folder.msg_check_xsd_off'),
                    'info')]
        schemas, lines = process.xsd_findings()
        if schemas is not None:
            lines.insert(0, (gettext(
                        'account_banking_folder.msg_check_xsd_ok',
                        folder=folder, count=schemas.count,
                        namespaces=', '.join(
                            n or '-' for n in schemas.namespaces) or '-'),
                    'info'))
        return lines

    def _check_line(self, name, path, finding):
        return gettext('account_banking_folder.msg_check_line',
            field=self._field_string(name), path=path,
            finding=finding or gettext(
                'account_banking_folder.msg_check_folder_ok'))

    def folder_findings(self, root):
        """(field, path, finding text or None) per folder of the active
        directions (F-CONF-09)"""
        result = []
        resolved = {}
        for name, path in self._path_items():
            try:
                target = paths.resolve(root, path)
            except paths.PathError as exception:
                message = _FINDINGS.get(exception.code)
                if message is None:
                    message = _PATH_REASONS[exception.code]
                result.append((name, path, gettext(
                            'account_banking_folder.' + message,
                            path=path, field=self._field_string(name),
                            directory=self.rec_name)))
                continue
            codes = paths.check_folder(
                target, read=name in READ_PATH_FIELDS)
            if codes:
                code, = codes
                if code == paths.NO_ACCESS:
                    message = gettext(
                        'account_banking_folder.msg_check_no_read_write'
                        if name in READ_PATH_FIELDS
                        else 'account_banking_folder.msg_check_no_write')
                else:
                    message = gettext(
                        'account_banking_folder.' + _FINDINGS[code])
                result.append((name, path, message))
                continue
            resolved[name] = target
            result.append((name, path, None))
        # staging on the same device as OUT_PAIN (D5, D6)
        if 'pain_staging_path' in resolved and 'pain_path' in resolved:
            if not paths.same_device(
                    resolved['pain_staging_path'], resolved['pain_path']):
                result = [
                    (n, p, f if n != 'pain_staging_path' else gettext(
                            'account_banking_folder.msg_check_other_device',
                            field=self._field_string('pain_path')))
                    for n, p, f in result]
        return result

    @classmethod
    @ModelView.button_action('account_banking_folder.wizard_directory_archive')
    def archive(cls, directories):
        pass

    @classmethod
    @ModelView.button
    def reactivate(cls, directories):
        """D7: active again, archive fields cleared; validate checks
        F-CONF-02, -03, -05 again"""
        cls.check_companies_access(directories)
        for directory in directories:
            if directory.active:
                continue
            directory._write_internal({
                    'active': True,
                    'archived_at': None,
                    'archived_by': None,
                    'archive_reason': None,
                    })


class DirectoryRelationMixin(HistoryMixin):
    """Relations of the directory with history (D7); changed only through
    the Many2Many field of the directory (F14): no access rights of their
    own, the directory sets the context of its create and write"""
    __slots__ = ()

    @classmethod
    def _check_through_directory(cls):
        if not Transaction().context.get(RELATION_CONTEXT):
            raise AccessError(gettext(
                    'account_banking_folder.msg_directory_relation'))

    @classmethod
    def create(cls, vlist):
        cls._check_through_directory()
        with without_check_access():
            return super().create(vlist)

    @classmethod
    def write(cls, *args):
        raise AccessError(
            gettext('account_banking_folder.msg_directory_relation'))

    @classmethod
    def delete(cls, records):
        if records:
            cls._check_through_directory()
        with without_check_access():
            super().delete(records)


class DirectoryCompany(DirectoryRelationMixin, ModelSQL):
    __name__ = 'banking.folder-company.company'
    __string__ = "Exchange Folder - Company"

    directory = fields.Many2One(
        'banking.folder', "Exchange Folder", required=True,
        ondelete='CASCADE')
    company = fields.Many2One(
        'company.company', "Company", required=True, ondelete='RESTRICT')


class DirectoryBankAccount(DirectoryRelationMixin, ModelSQL):
    __name__ = 'banking.folder-bank.account'
    __string__ = "Exchange Folder - Bank Account"

    directory = fields.Many2One(
        'banking.folder', "Exchange Folder", required=True,
        ondelete='CASCADE')
    bank_account = fields.Many2One(
        'bank.account', "Bank Account", required=True, ondelete='RESTRICT')


class DirectoryStatementRule(metaclass=PoolMeta):
    "Only with account_statement_rule (extras_depend)"
    __name__ = 'banking.folder'

    camt_apply_rules = fields.Boolean(
        "Apply Statement Rules", states={
            'invisible': ~Eval('camt_import'),
            },
        help="Apply the statement rules to the imported statements.")

    @staticmethod
    def default_camt_apply_rules():
        return True


class DirectoryArchiveStart(ModelView):
    __name__ = 'banking.folder.archive.start'
    __string__ = "Archive Exchange Folder"

    directories = fields.Many2Many(
        'banking.folder', None, None, "Exchange Folders", readonly=True)
    reason = fields.Text("Reason", required=True)
    confirm = fields.Boolean(
        "Yes, archive the exchange folders",
        help="Archived exchange folders are not processed any more; their "
        "folders can be used by other exchange folders.")


class DirectoryArchive(Wizard):
    "Archive exchange directories with confirmation and reason (D7)"
    __name__ = 'banking.folder.archive'

    start = StateView(
        'banking.folder.archive.start',
        'account_banking_folder.directory_archive_start_view_form', [
            Button("Cancel", 'end', 'tryton-cancel'),
            Button("Archive", 'archive', 'tryton-ok', default=True,
                states={
                    'readonly': (~Eval('confirm', False)
                        | ~Eval('reason')),
                    }),
            ])
    archive = StateTransition()

    def default_start(self, fields):
        return {
            'directories': [d.id for d in self.records if d.active],
            'confirm': False,
            }

    def transition_archive(self):
        pool = Pool()
        ModelAccess = pool.get('ir.model.access')
        Directory = pool.get('banking.folder')
        # the server checks confirmation and reason again
        reason = (self.start.reason or '').strip()
        if not self.start.confirm or not reason:
            raise UserError(gettext(
                    'account_banking_folder.msg_directory_archive_reason'))
        ModelAccess.check(Directory.__name__, 'write')
        directories = [d for d in self.records if d.active]
        Directory.check_companies_access(directories)
        now = datetime.datetime.now()
        user = Transaction().user
        for directory in directories:
            directory._write_internal({
                    'active': False,
                    'archived_at': now,
                    'archived_by': user,
                    'archive_reason': reason,
                    })
        return 'end'


class DirectoryCheckResult(ModelView):
    __name__ = 'banking.folder.check.result'
    __string__ = "Check Exchange Folders"

    result = fields.Text("Result", readonly=True)
    runs = fields.Many2Many(
        'banking.run', None, None, "Runs", readonly=True,
        help="The runs of the check with all steps.")


class DirectoryCheck(Wizard):
    """Check Folders with result dialog (S08 F10): one run per
    directory, the result of all selected directories on one page"""
    __name__ = 'banking.folder.check'

    start = StateTransition()
    result = StateView(
        'banking.folder.check.result',
        'account_banking_folder.directory_check_result_view_form', [
            Button("OK", 'end', 'tryton-ok', default=True),
            ])

    def transition_start(self):
        pool = Pool()
        Directory = pool.get('banking.folder')
        paragraphs = []
        runs = []
        for directory, run_id, findings in Directory.check_folders(
                self.records):
            failed = [f for f in findings if f[2]]
            if failed:
                head = gettext(
                    'account_banking_folder.msg_check_failed',
                    directory=directory.rec_name, count=len(failed))
            else:
                head = gettext(
                    'account_banking_folder.msg_check_ok',
                    directory=directory.rec_name)
            lines = [head]
            lines.extend(
                '- ' + directory._check_line(*f) for f in findings)
            lines.append(gettext(
                    'account_banking_folder.msg_check_run', run=run_id))
            paragraphs.append('\n'.join(lines))
            runs.append(run_id)
            logger.info(
                "check of exchange folder %s: %s folder(s) with findings "
                "(run %s)", directory.id, len(failed), run_id)
        # S11 (F7): the XSD folder once for all directories
        lines = [gettext('account_banking_folder.msg_check_xsd_head')]
        lines.extend('- ' + t for t, _ in Directory.xsd_check_lines())
        paragraphs.append('\n'.join(lines))
        self.result.result = '\n\n'.join(paragraphs)
        self.result.runs = runs
        return 'result'

    def default_result(self, fields):
        return {
            'result': self.result.result,
            'runs': [int(r) for r in self.result.runs],
            }
