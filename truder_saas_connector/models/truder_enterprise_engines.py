# -*- coding: utf-8 -*-
import json
import logging
from odoo import api, fields, models, _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class TruderSyncLogV29Ext(models.Model):
    _inherit = "truder.sync.log"

    category = fields.Selection(selection_add=[
        ("accounting_journals", "القيود المحاسبية"),
        ("disciplinary", "الجزاءات المتدرجة (180 يوم)"),
        ("leave_policies", "سياسات الإجازات"),
    ])


class TruderAccountingBatch(models.Model):
    _name = "truder.accounting.batch"
    _description = "Truder SaaS Balanced Accounting Journal Batch"
    _order = "id desc"
    _rec_name = "batch_ref"

    def action_truder_sync_all_from_anywhere(self, *args, **kwargs):
        return self.env["truder.config"].sudo().action_global_quick_sync()

    external_id = fields.Char(string="معرف الدفعة في Truder", index=True, readonly=True)
    batch_ref = fields.Char(string="مرجع القيد المحاسبي", required=True)
    config_id = fields.Many2one("truder.config", string="اتصال Truder", ondelete="cascade")
    company_id = fields.Many2one("res.company", string="الشركة", default=lambda self: self.env.company)

    journal_type = fields.Selection([
        ("payroll", "قيد مسير الرواتب والأجور"),
        ("loans_custody", "قيد السلف وتسوية العهد"),
        ("leave_provision", "قيد مخصص الإجازات الشهري"),
        ("eos_provision", "قيد مخصص مكافأة نهاية الخدمة"),
    ], string="نوع القيد", default="payroll", required=True)

    period_month = fields.Char(string="الفترة المالية (YYYY-MM)", required=True)
    total_debit = fields.Float(string="إجمالي المدين", digits=(14, 2), readonly=True)
    total_credit = fields.Float(string="إجمالي الدائن", digits=(14, 2), readonly=True)
    is_balanced = fields.Boolean(string="قيد موزون 100%؟", default=True, readonly=True)
    odoo_move_id = fields.Integer(string="رقم قيد اليومية في أودو (account.move)", default=0, readonly=True)
    state = fields.Selection([
        ("synced", "مستورد وجاهز للترحيل"),
        ("posted_odoo", "تم إنشاء قيد account.move"),
    ], string="الحالة", default="synced")

    line_ids = fields.One2many("truder.accounting.batch.line", "batch_id", string="بنود القيد المحاسبي")

    def action_create_odoo_account_move(self):
        self.ensure_one()
        if "account.move" not in self.env:
            raise UserError(_("موديول المحاسبة (Accounting / Invoicing) غير مفعل في قاعدة بيانات أودو الحالية."))
        if self.odoo_move_id:
            return {
                "type": "ir.actions.act_window",
                "name": _("قيد اليومية في أودو"),
                "res_model": "account.move",
                "res_id": self.odoo_move_id,
                "view_mode": "form",
            }

        Account = self.env["account.account"].sudo()
        Journal = self.env["account.journal"].sudo()
        Move = self.env["account.move"].sudo()

        ver_str = self.env["ir.module.module"].sudo().search([("name", "=", "base")], limit=1).latest_version or "17.0"
        major_v = int(ver_str.split(".")[0]) if ver_str.split(".")[0].isdigit() else 17

        j_dom = [("type", "=", "general")]
        if "company_id" in Journal._fields:
            j_dom.append(("company_id", "=", self.company_id.id))
        journal = Journal.search(j_dom, limit=1)
        if not journal:
            raise UserError(_("لم يتم العثور على دفتر يومية عام (General Journal) في محاسبة أودو."))

        move_lines = []
        for ln in self.line_ids:
            acc_dom = [("code", "=", (ln.account_code or "").strip())]
            if "company_ids" in Account._fields:
                acc_dom.append(("company_ids", "in", [self.company_id.id]))
            elif "company_id" in Account._fields:
                acc_dom.append(("company_id", "=", self.company_id.id))
            acc = Account.search(acc_dom, limit=1) or Account.search([("code", "=", (ln.account_code or "").strip())], limit=1)
            if not acc:
                raise UserError(_("كود الحساب (%s - %s) غير موجود في شجرة حسابات أودو. يرجى مطابقة رقم الحساب من مركز القيود.") % (ln.account_code, ln.account_name))

            vals = {
                "account_id": acc.id,
                "name": ln.description or ln.account_name or self.batch_ref,
                "debit": round(float(ln.debit or 0.0), 2),
                "credit": round(float(ln.credit or 0.0), 2),
            }
            move_lines.append((0, 0, vals))

        if not move_lines:
            raise UserError(_("لا توجد أسطر في هذا القيد لترحيلها."))

        m_date = f"{self.period_month}-28" if self.period_month and len(self.period_month) == 7 else fields.Date.context_today(self)
        move = Move.create({
            "move_type": "entry",
            "journal_id": journal.id,
            "ref": self.batch_ref,
            "date": m_date,
            "line_ids": move_lines,
        })
        self.write({"odoo_move_id": move.id, "state": "posted_odoo"})
        return {
            "type": "ir.actions.act_window",
            "name": _("قيد اليومية المنشأ في أودو"),
            "res_model": "account.move",
            "res_id": move.id,
            "view_mode": "form",
        }


class TruderAccountingBatchLine(models.Model):
    _name = "truder.accounting.batch.line"
    _description = "Truder SaaS Accounting Journal Line"

    batch_id = fields.Many2one("truder.accounting.batch", string="الدفعة", required=True, ondelete="cascade")
    account_code = fields.Char(string="رقم الحساب", required=True)
    account_name = fields.Char(string="اسم الحساب")
    description = fields.Char(string="البيان")
    cost_center_code = fields.Char(string="مركز التكلفة")
    debit = fields.Float(string="مدين (Debit)", digits=(14, 2), default=0.0)
    credit = fields.Float(string="دائن (Credit)", digits=(14, 2), default=0.0)


class TruderDisciplinaryPenalty(models.Model):
    _name = "truder.disciplinary.penalty"
    _description = "Truder SaaS Progressive Disciplinary Penalty (180-Day Reset)"
    _order = "id desc"
    _rec_name = "violation_title"

    def action_truder_sync_all_from_anywhere(self, *args, **kwargs):
        return self.env["truder.config"].sudo().action_global_quick_sync()

    external_id = fields.Char(string="رقم القرار في Truder", index=True, readonly=True)
    config_id = fields.Many2one("truder.config", string="اتصال Truder", ondelete="cascade")
    company_id = fields.Many2one("res.company", string="الشركة", default=lambda self: self.env.company)
    employee_id = fields.Many2one("hr.employee", string="الموظف", index=True)
    employee_name = fields.Char(string="اسم الموظف")
    violation_code = fields.Char(string="كود المخالفة")
    violation_title = fields.Char(string="بند المخالفة / القرار الجزائي", required=True)
    recurrence_count = fields.Integer(string="درجة التكرار (1-4)", default=1)
    reset_window_days = fields.Integer(string="نافذة التصفير (يوم)", default=180)
    was_reset_180d = fields.Boolean(string="تم تصفير العداد (>180 يوم)؟", default=False)
    deduction_days = fields.Float(string="أيام الخصم", digits=(8, 2), default=0.0)
    deduction_amount = fields.Float(string="مبلغ الجزاء (ر.س)", digits=(12, 2), default=0.0)
    ack_code = fields.Char(string="كود إقرار الموظف (6 أرقام)")
    is_acknowledged = fields.Boolean(string="أقرّ الموظف؟", default=False)
    violation_date = fields.Char(string="تاريخ القرار")


class TruderLeavePolicy(models.Model):
    _name = "truder.leave.policy"
    _description = "Truder SaaS Leave Entitlement Policy & Statutory Guardrail"
    _order = "id asc"

    def action_truder_sync_all_from_anywhere(self, *args, **kwargs):
        return self.env["truder.config"].sudo().action_global_quick_sync()

    external_id = fields.Char(string="المعرف في Truder", index=True, readonly=True)
    config_id = fields.Many2one("truder.config", string="اتصال Truder", ondelete="cascade")
    company_id = fields.Many2one("res.company", string="الشركة", default=lambda self: self.env.company)
    name = fields.Char(string="نوع الإجازة", required=True)
    name_en = fields.Char(string="الاسم بالإنجليزية")
    configured_days = fields.Integer(string="رصيد المنشأة المعتمد (يوم)", default=21)
    statutory_min_days = fields.Integer(string="الحد الأدنى لنظام العمل", default=21)
    variance_days = fields.Integer(string="الفارق عن النظام", default=0)
    compliance_status = fields.Selection([
        ("compliant", "متوافق مع نظام العمل ✅"),
        ("bonus_above_law", "ميزة إضافية للموظف ✨"),
        ("below_statutory_minimum", "أقل من الحد النظامي (تجاوز إداري) ⚠️"),
        ("flexible", "سياسة مرنة"),
    ], string="حالة التوافق النظامي", default="compliant")
    is_paid = fields.Boolean(string="مدفوعة الأجر؟", default=True)


class TruderConfigV29Ext(models.Model):
    _inherit = "truder.config"

    sync_accounting_journals = fields.Boolean(string="سحب القيود المحاسبية الموزونة (رواتب/سلف/مخصصات)", default=True)
    sync_disciplinary = fields.Boolean(string="سحب لائحة الجزاءات المتدرجة (تصفير 180 يوم)", default=True)
    sync_leave_policies = fields.Boolean(string="مزامنة سياسات الإجازات ودرع التوافق النظامي", default=True)

    def _v29_extract_dict(self, raw):
        if isinstance(raw, dict):
            return raw
        if isinstance(raw, tuple):
            for item in raw:
                if isinstance(item, dict):
                    return item
                if isinstance(item, (str, bytes)):
                    try:
                        return json.loads(item)
                    except Exception:
                        pass
        if isinstance(raw, (str, bytes)):
            try:
                return json.loads(raw)
            except Exception:
                return {}
        return {}

    def action_sync_accounting_journals(self):
        self.ensure_one()
        ver_str = self.env["ir.module.module"].sudo().search([("name", "=", "base")], limit=1).latest_version or "17.0"
        major_v = int(ver_str.split(".")[0]) if ver_str.split(".")[0].isdigit() else 17
        path = f"/api/external/v1/accounting-journals?odoo_version={major_v}"
        data = self._v29_extract_dict(self._api_request('GET', path))
        batches = data.get("batches") or []
        Batch = self.env["truder.accounting.batch"].sudo()
        cnt = 0
        for b in batches:
            ext_id = str(b.get("id") or b.get("batch_ref"))
            if not ext_id:
                continue
            existing = Batch.search([("external_id", "=", ext_id), ("company_id", "=", self.company_id.id)], limit=1)
            vals = {
                "external_id": ext_id,
                "batch_ref": b.get("batch_ref") or f"JRN-{ext_id}",
                "config_id": self.id,
                "company_id": self.company_id.id,
                "journal_type": b.get("journal_type") if b.get("journal_type") in ("payroll", "loans_custody", "leave_provision", "eos_provision") else "payroll",
                "period_month": b.get("period_month") or "",
                "total_debit": float(b.get("total_debit") or 0.0),
                "total_credit": float(b.get("total_credit") or 0.0),
                "is_balanced": bool(b.get("is_balanced", True)),
            }
            lines_cmds = [(5, 0, 0)]
            for ln in (b.get("lines") or []):
                lines_cmds.append((0, 0, {
                    "account_code": str(ln.get("account_code") or "0000"),
                    "account_name": str(ln.get("account_name") or ""),
                    "description": str(ln.get("description") or ln.get("label") or ""),
                    "cost_center_code": str(ln.get("cost_center_code") or ""),
                    "debit": float(ln.get("debit") or 0.0),
                    "credit": float(ln.get("credit") or 0.0),
                }))
            vals["line_ids"] = lines_cmds
            if existing:
                if not existing.odoo_move_id:
                    existing.write(vals)
            else:
                Batch.create(vals)
            cnt += 1
        return cnt

    def action_sync_disciplinary(self):
        self.ensure_one()
        path = "/api/external/v1/disciplinary-penalties"
        data = self._v29_extract_dict(self._api_request('GET', path))
        rows = data.get("penalties") or []
        Pen = self.env["truder.disciplinary.penalty"].sudo()
        Emp = self.env["hr.employee"].with_context(active_test=False).sudo()
        cnt = 0
        for r in rows:
            ext_id = str(r.get("id") or "")
            if not ext_id:
                continue
            emp_rec = False
            if r.get("employee_id"):
                emp_rec = Emp.search([("truder_employee_id", "=", str(r.get("employee_id"))), ("company_id", "in", [self.company_id.id, False])], limit=1)
            vals = {
                "external_id": ext_id,
                "config_id": self.id,
                "company_id": self.company_id.id,
                "employee_id": emp_rec.id if emp_rec else False,
                "employee_name": str(r.get("employee_name") or (emp_rec.name if emp_rec else "")),
                "violation_code": str(r.get("violation_code") or ""),
                "violation_title": str(r.get("violation_title") or "مخالفة إدارية"),
                "recurrence_count": int(r.get("recurrence_count") or 1),
                "reset_window_days": int(r.get("reset_window_days") or 180),
                "was_reset_180d": bool(r.get("was_reset_after_180d", False)),
                "deduction_days": float(r.get("deduction_days") or 0.0),
                "deduction_amount": float(r.get("deduction_amount") or 0.0),
                "ack_code": str(r.get("ack_code") or ""),
                "is_acknowledged": bool(r.get("is_acknowledged", False)),
                "violation_date": str(r.get("created_at") or "")[:10],
            }
            ex = Pen.search([("external_id", "=", ext_id), ("company_id", "=", self.company_id.id)], limit=1)
            if ex:
                ex.write(vals)
            else:
                Pen.create(vals)
            cnt += 1
        return cnt

    def action_sync_leave_policies(self):
        self.ensure_one()
        path = "/api/external/v1/leave-policies"
        data = self._v29_extract_dict(self._api_request('GET', path))
        rows = data.get("policies") or []
        Pol = self.env["truder.leave.policy"].sudo()
        cnt = 0
        for r in rows:
            ext_id = str(r.get("id") or r.get("name") or "")
            if not ext_id:
                continue
            st = r.get("compliance_status")
            if st not in ("compliant", "bonus_above_law", "below_statutory_minimum", "flexible"):
                st = "compliant"
            vals = {
                "external_id": ext_id,
                "config_id": self.id,
                "company_id": self.company_id.id,
                "name": str(r.get("name") or "إجازة"),
                "name_en": str(r.get("name_en") or ""),
                "configured_days": int(r.get("configured_days") or 0),
                "statutory_min_days": int(r.get("statutory_min_days") or 0),
                "variance_days": int(r.get("variance_days") or 0),
                "compliance_status": st,
                "is_paid": bool(r.get("is_paid", True)),
            }
            ex = Pol.search([("external_id", "=", ext_id), ("company_id", "=", self.company_id.id)], limit=1)
            if ex:
                ex.write(vals)
            else:
                Pol.create(vals)
            cnt += 1
        return cnt

    def action_sync_all_now(self):
        res = super(TruderConfigV29Ext, self).action_sync_all_now()
        extra_notes = []
        try:
            if getattr(self, "sync_accounting_journals", True):
                extra_notes.append(f"القيود المحاسبية: {self.action_sync_accounting_journals()}")
            if getattr(self, "sync_disciplinary", True):
                extra_notes.append(f"الجزاءات (180 يوم): {self.action_sync_disciplinary()}")
            if getattr(self, "sync_leave_policies", True):
                extra_notes.append(f"سياسات الإجازات: {self.action_sync_leave_policies()}")
            if extra_notes and self.last_status_note:
                self.write({"last_status_note": self.last_status_note + " | " + " | ".join(extra_notes)})
        except Exception as e:
            _logger.warning("Truder v2.9 extra engines sync warning: %s", e)
        return res
