# -*- coding: utf-8 -*-
from odoo import api, fields, models


class TruderLoan(models.Model):
    _name = "truder.loan"
    _description = "Truder SaaS Employee Loan & Financial Advance"
    _order = "transaction_date desc, id desc"
    _rec_name = "display_title"

    external_id = fields.Char(string="رقم السلفة في Truder", index=True, readonly=True)
    config_id = fields.Many2one(
        "truder.config",
        string="اتصال Truder",
        default=lambda self: self.env["truder.config"].sudo().search([("active", "=", True)], limit=1),
        ondelete="cascade",
    )
    company_id = fields.Many2one("res.company", string="الشركة", default=lambda self: self.env.company)
    employee_id = fields.Many2one("hr.employee", string="الموظف المستفيد", required=True, index=True)
    department_id = fields.Many2one(related="employee_id.department_id", string="القسم", readonly=True)

    loan_type = fields.Selection([
        ("loan", "سلفة مالية للموظف"),
        ("repayment", "دفعة سداد / استرداد"),
        ("bonus", "مكافأة مالية معتمدة"),
    ], string="نوع المعاملة", default="loan", required=True)

    transaction_date = fields.Date(string="تاريخ المعاملة", required=True, default=fields.Date.context_today)
    amount = fields.Float(string="إجمالي المبلغ", required=True, digits=(12, 2))
    monthly_installment = fields.Float(string="القسط الشهري المستقطع", digits=(12, 2))
    paid_amount = fields.Float(string="المبلغ المسدد", digits=(12, 2), default=0.0)
    remaining_amount = fields.Float(string="الرصيد المتبقي", compute="_compute_loan_metrics", digits=(12, 2))
    installments_count = fields.Integer(string="عدد الأقساط التقديري", compute="_compute_loan_metrics")
    progress_rate = fields.Float(string="نسبة السداد %", compute="_compute_loan_metrics")

    reason = fields.Text(string="سبب الطلب / البيان المالي")
    has_signature = fields.Boolean(string="موقّعة إلكترونياً؟", readonly=True)
    signature_image = fields.Binary(string="توقيع الموظف الإلكتروني", attachment=False, readonly=True)

    state = fields.Selection([
        ("pending", "قيد المراجعة"),
        ("pending_signature", "بانتظار توقيع الموظف"),
        ("approved", "معتمدة وقائمة"),
        ("paid", "مسددة ومقفلة"),
        ("rejected", "مرفوضة"),
    ], string="حالة السلفة", default="pending", required=True)

    display_title = fields.Char(string="المرجع", compute="_compute_loan_metrics")

    @api.depends("amount", "paid_amount", "monthly_installment", "employee_id", "loan_type")
    def _compute_loan_metrics(self):
        type_lbl = {"loan": "سلفة", "repayment": "سداد", "bonus": "مكافأة"}
        for rec in self:
            amt = max(0.0, float(rec.amount or 0.0))
            paid = max(0.0, float(rec.paid_amount or 0.0))
            rem = max(0.0, amt - paid)
            rec.remaining_amount = rem
            rec.progress_rate = round((min(amt, paid) / amt) * 100.0, 1) if amt > 0 else 0.0
            inst = float(rec.monthly_installment or 0.0)
            rec.installments_count = int(round(amt / inst)) if (amt > 0 and inst > 0) else 0
            emp_n = rec.employee_id.name or ""
            rec.display_title = f"{type_lbl.get(rec.loan_type, 'سلفة')} — {emp_n} ({amt:,.2f})"

    def action_truder_sync_all_from_anywhere(self, *args, **kwargs):
        return self.env["truder.config"].sudo().action_global_quick_sync()

    def action_approve_loan(self):
        self.write({"state": "approved"})

    def action_mark_loan_paid(self):
        for rec in self:
            rec.write({"state": "paid", "paid_amount": rec.amount})

    def action_reject_loan(self):
        self.write({"state": "rejected"})

    @api.model_create_multi
    def create(self, vals_list):
        recs = super(TruderLoan, self).create(vals_list)
        if not self.env.context.get("truder_skip_cloud_push"):
            cfg = recs[:1].config_id or self.env["truder.config"].sudo().search([("active", "=", True), ("access_key", "!=", False)], limit=1)
            if cfg and getattr(cfg, "sync_loans", True):
                try:
                    cfg._push_odoo_loans_to_cloud(recs)
                except Exception:
                    pass
        return recs

    def write(self, vals):
        res = super(TruderLoan, self).write(vals)
        watched = {"employee_id", "loan_type", "amount", "paid_amount", "monthly_installment", "reason", "transaction_date", "state"}
        if not self.env.context.get("truder_skip_cloud_push") and (watched & set(vals.keys())):
            cfg = self[:1].config_id or self.env["truder.config"].sudo().search([("active", "=", True), ("access_key", "!=", False)], limit=1)
            if cfg and getattr(cfg, "sync_loans", True):
                try:
                    cfg._push_odoo_loans_to_cloud(self)
                except Exception:
                    pass
        return res


class TruderCustodyAsset(models.Model):
    _name = "truder.custody.asset"
    _description = "Truder SaaS Physical Asset Custody"
    _order = "assigned_date desc, id desc"
    _rec_name = "asset_name"

    external_id = fields.Char(string="رقم سجل العهدة في Truder", index=True, readonly=True)
    truder_asset_id = fields.Char(string="معرف الأصل في المستودع", readonly=True)
    config_id = fields.Many2one(
        "truder.config",
        string="اتصال Truder",
        default=lambda self: self.env["truder.config"].sudo().search([("active", "=", True)], limit=1),
        ondelete="cascade",
    )
    company_id = fields.Many2one("res.company", string="الشركة", default=lambda self: self.env.company)
    employee_id = fields.Many2one("hr.employee", string="الموظف المستلم", required=True, index=True)
    department_id = fields.Many2one(related="employee_id.department_id", string="القسم", readonly=True)

    asset_name = fields.Char(string="اسم الأصل / العهدة العينية", required=True)
    category = fields.Char(string="تصنيف الأصل", default="أجهزة ومعدات")
    serial_number = fields.Char(string="الرقم التسلسلي / اللوحة")
    purchase_price = fields.Float(string="القيمة التقديرية للأصل", digits=(12, 2))

    assigned_date = fields.Date(string="تاريخ التسليم للموظف", required=True, default=fields.Date.context_today)
    returned_date = fields.Date(string="تاريخ الإخلاء والاسترداد")
    notes = fields.Text(string="حالة الأصل وملاحظات التسليم / الإخلاء")

    has_signature = fields.Boolean(string="موقّع بالاستلام؟", readonly=True)
    signature_image = fields.Binary(string="توقيع استلام العهدة", attachment=False, readonly=True)

    state = fields.Selection([
        ("assigned", "مسلّمة في عهدة الموظف"),
        ("returned", "مستردة ومخلاة الطرف"),
    ], string="حالة العهدة", default="assigned", required=True)

    def action_truder_sync_all_from_anywhere(self, *args, **kwargs):
        return self.env["truder.config"].sudo().action_global_quick_sync()

    def action_assign_custody(self):
        self.write({"state": "assigned", "returned_date": False})

    def action_return_and_clear_custody(self):
        self.write({"state": "returned", "returned_date": fields.Date.context_today(self)})

    @api.model_create_multi
    def create(self, vals_list):
        recs = super(TruderCustodyAsset, self).create(vals_list)
        if not self.env.context.get("truder_skip_cloud_push"):
            cfg = recs[:1].config_id or self.env["truder.config"].sudo().search([("active", "=", True), ("access_key", "!=", False)], limit=1)
            if cfg and getattr(cfg, "sync_custody_assets", True):
                try:
                    cfg._push_odoo_custody_assets_to_cloud(recs)
                except Exception:
                    pass
        return recs

    def write(self, vals):
        res = super(TruderCustodyAsset, self).write(vals)
        watched = {"employee_id", "asset_name", "category", "serial_number", "purchase_price", "assigned_date", "returned_date", "notes", "state"}
        if not self.env.context.get("truder_skip_cloud_push") and (watched & set(vals.keys())):
            cfg = self[:1].config_id or self.env["truder.config"].sudo().search([("active", "=", True), ("access_key", "!=", False)], limit=1)
            if cfg and getattr(cfg, "sync_custody_assets", True):
                try:
                    cfg._push_odoo_custody_assets_to_cloud(self)
                except Exception:
                    pass
        return res


class TruderCustodyFinancial(models.Model):
    _name = "truder.custody.financial"
    _description = "Truder SaaS Financial Petty Cash Custody & Expense Settlement"
    _order = "tx_date desc, id desc"
    _rec_name = "description"

    external_id = fields.Char(string="مرجع الحركة في Truder", index=True, readonly=True)
    config_id = fields.Many2one(
        "truder.config",
        string="اتصال Truder",
        default=lambda self: self.env["truder.config"].sudo().search([("active", "=", True)], limit=1),
        ondelete="cascade",
    )
    company_id = fields.Many2one("res.company", string="الشركة", default=lambda self: self.env.company)
    employee_id = fields.Many2one("hr.employee", string="الموظف صاحب العهدة", required=True, index=True)
    department_id = fields.Many2one(related="employee_id.department_id", string="القسم", readonly=True)

    tx_type = fields.Selection([
        ("allocation", "💵 صرف / تغذية عهدة نقدية"),
        ("expense", "🧾 فاتورة مصروف / تصفية من العهدة"),
    ], string="نوع الحركة المالية", default="allocation", required=True)

    tx_date = fields.Date(string="تاريخ الحركة", required=True, default=fields.Date.context_today)
    amount = fields.Float(string="المبلغ", required=True, digits=(12, 2))
    description = fields.Char(string="البيان / تفاصيل الصرف أو الفاتورة", required=True, default="صرف عهدة مالية تشغيلية")

    receipt_url = fields.Char(string="رابط صورة الفاتورة / الإيصال")
    approved_by_name = fields.Char(string="المعتمد")
    rejection_reason = fields.Text(string="سبب الرفض المحاسبي (إن وجد)")

    wallet_allocated = fields.Float(string="إجمالي العهد المصروفة للموظف", readonly=True, digits=(12, 2))
    wallet_balance = fields.Float(string="الرصيد النقدي المتبقي بعهدته", readonly=True, digits=(12, 2))

    has_signature = fields.Boolean(string="موقّع بالاستلام؟", readonly=True)
    signature_image = fields.Binary(string="توقيع استلام العهدة النقدية", attachment=False, readonly=True)

    state = fields.Selection([
        ("pending", "قيد المراجعة / الاستلام"),
        ("approved", "معتمدة ومقيدة"),
        ("rejected", "مرفوضة"),
    ], string="الحالة المحاسبية", default="pending", required=True)

    def action_truder_sync_all_from_anywhere(self, *args, **kwargs):
        return self.env["truder.config"].sudo().action_global_quick_sync()

    def action_approve_financial(self):
        self.write({"state": "approved", "approved_by_name": self.env.user.name})
        cfg = self[:1].config_id or self.env["truder.config"].sudo().search([("active", "=", True)], limit=1)
        if cfg:
            try:
                cfg.action_sync_custody_financial()
            except Exception:
                pass

    def action_reject_financial(self):
        for rec in self:
            vals = {"state": "rejected", "approved_by_name": self.env.user.name}
            if not rec.rejection_reason:
                vals["rejection_reason"] = f"تم الرفض المالي عبر Odoo ERP ({self.env.user.name})"
            rec.write(vals)
        cfg = self[:1].config_id or self.env["truder.config"].sudo().search([("active", "=", True)], limit=1)
        if cfg:
            try:
                cfg.action_sync_custody_financial()
            except Exception:
                pass

    def action_open_receipt_url(self):
        self.ensure_one()
        if not self.receipt_url:
            return False
        return {"type": "ir.actions.act_url", "url": self.receipt_url, "target": "new"}

    @api.model_create_multi
    def create(self, vals_list):
        recs = super(TruderCustodyFinancial, self).create(vals_list)
        if not self.env.context.get("truder_skip_cloud_push"):
            cfg = recs[:1].config_id or self.env["truder.config"].sudo().search([("active", "=", True), ("access_key", "!=", False)], limit=1)
            if cfg and getattr(cfg, "sync_custody_finance", True):
                try:
                    cfg._push_odoo_custody_financial_to_cloud(recs)
                    cfg.action_sync_custody_financial()
                except Exception:
                    pass
        return recs

    def write(self, vals):
        res = super(TruderCustodyFinancial, self).write(vals)
        watched = {"employee_id", "tx_type", "tx_date", "amount", "description", "rejection_reason", "state"}
        if not self.env.context.get("truder_skip_cloud_push") and (watched & set(vals.keys())):
            cfg = self[:1].config_id or self.env["truder.config"].sudo().search([("active", "=", True), ("access_key", "!=", False)], limit=1)
            if cfg and getattr(cfg, "sync_custody_finance", True):
                try:
                    cfg._push_odoo_custody_financial_to_cloud(self)
                except Exception:
                    pass
        return res


class TruderTask(models.Model):
    _name = "truder.task"
    _description = "Truder SaaS Field & Operational Task Assignment"
    _order = "task_date desc, id desc"
    _rec_name = "title"

    external_id = fields.Char(string="رقم المهمة في Truder", index=True, readonly=True)
    config_id = fields.Many2one(
        "truder.config",
        string="اتصال Truder",
        default=lambda self: self.env["truder.config"].sudo().search([("active", "=", True)], limit=1),
        ondelete="cascade",
    )
    company_id = fields.Many2one("res.company", string="الشركة", default=lambda self: self.env.company)
    title = fields.Char(string="عنوان المهمة / التكليف", required=True)
    employee_id = fields.Many2one("hr.employee", string="الموظف المكلّف", required=True, index=True)
    supervisor_id = fields.Many2one("hr.employee", string="المشرف / المكلِّف")
    department_id = fields.Many2one(related="employee_id.department_id", string="القسم", readonly=True)

    task_date = fields.Date(string="تاريخ التكليف", required=True, default=fields.Date.context_today)
    progress = fields.Integer(string="نسبة الإنجاز %", default=0)
    is_exit_mission = fields.Boolean(string="مهمة خروج ميداني؟", default=False)
    allow_delegation = fields.Boolean(string="السماح بالتفويض؟", default=False)

    description = fields.Text(string="تفاصيل وتوجيهات المهمة")
    attachment_url = fields.Char(string="رابط المرفق")
    replies_count = fields.Integer(string="عدد الردود", readonly=True)
    replies_summary = fields.Text(string="سجل ردود ومتابعات الجوال", readonly=True)
    new_reply_draft = fields.Text(string="إرسال رد / توجيه فوري لجوال الموظف")

    state = fields.Selection([
        ("pending", "بانتظار البدء"),
        ("in_progress", "جاري التنفيذ"),
        ("pending_approval", "بانتظار اعتماد المشرف"),
        ("completed", "مكتملة ومعتمدة"),
    ], string="حالة المهمة", default="pending", required=True)

    @api.onchange("employee_id")
    def _onchange_emp_set_supervisor(self):
        if self.employee_id and self.employee_id.parent_id and not self.supervisor_id:
            self.supervisor_id = self.employee_id.parent_id

    def action_truder_sync_all_from_anywhere(self, *args, **kwargs):
        return self.env["truder.config"].sudo().action_global_quick_sync()

    def action_set_in_progress(self):
        for rec in self:
            rec.write({"state": "in_progress", "progress": max(25, rec.progress or 0)})

    def action_complete_and_approve_task(self):
        self.write({"state": "completed", "progress": 100})

    def action_reopen_task(self):
        self.write({"state": "in_progress", "progress": 50})

    def action_send_reply_now(self):
        cfg = self[:1].config_id or self.env["truder.config"].sudo().search([("active", "=", True)], limit=1)
        if cfg:
            cfg._push_odoo_tasks_to_cloud(self)
            cfg.action_sync_tasks()

    def action_open_task_attachment(self):
        self.ensure_one()
        if not self.attachment_url:
            return False
        return {"type": "ir.actions.act_url", "url": self.attachment_url, "target": "new"}

    @api.model_create_multi
    def create(self, vals_list):
        for v in vals_list:
            if v.get("employee_id") and not v.get("supervisor_id"):
                emp = self.env["hr.employee"].sudo().browse(int(v["employee_id"]))
                if emp.parent_id:
                    v["supervisor_id"] = emp.parent_id.id
        recs = super(TruderTask, self).create(vals_list)
        if not self.env.context.get("truder_skip_cloud_push"):
            cfg = recs[:1].config_id or self.env["truder.config"].sudo().search([("active", "=", True), ("access_key", "!=", False)], limit=1)
            if cfg and getattr(cfg, "sync_tasks", True):
                try:
                    cfg._push_odoo_tasks_to_cloud(recs)
                except Exception:
                    pass
        return recs

    def write(self, vals):
        res = super(TruderTask, self).write(vals)
        watched = {"title", "employee_id", "supervisor_id", "progress", "is_exit_mission", "allow_delegation", "description", "new_reply_draft", "state"}
        if not self.env.context.get("truder_skip_cloud_push") and (watched & set(vals.keys())):
            cfg = self[:1].config_id or self.env["truder.config"].sudo().search([("active", "=", True), ("access_key", "!=", False)], limit=1)
            if cfg and getattr(cfg, "sync_tasks", True):
                try:
                    cfg._push_odoo_tasks_to_cloud(self)
                except Exception:
                    pass
        return res
