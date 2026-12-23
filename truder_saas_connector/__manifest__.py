# -*- coding: utf-8 -*-
{'name': 'Truder SaaS Enterprise ERP Connector (Employee 360 & Camera Biometrics)',
 'summary': 'Employee 360, 2-Way Org Hierarchy, Loans, Asset & Financial Custody, Tasks, Leaves & '
            'Camera Biometrics',
 'description': '\n'
                'Truder SaaS Official Odoo ERP Connector (v17.0.2.9.0)\n'
                '=========================================================\n'
                '- Employee 360 Profile inside hr.employee (Smart Buttons & Dedicated Tabs per '
                'Employee)\n'
                '- Camera Selfie Verification (Check-in & Check-out Photos) + Google Maps GPS Pin\n'
                '- Strict Separation: Daily Leaves (in Days) vs. Hourly Permissions & Punch '
                'Excuses (in Hours)\n'
                '- Bi-Directional Cloud Approval Sync & Zero-Trust HMAC-SHA256 Security\n'
                '    ',
 'author': 'Truder Technologies LLC',
 'website': 'https://trudersaas.com',
 'category': 'Human Resources/Attendances',
 'version': '17.0.2.9.2',
 'license': 'OPL-1',
 'depends': ['base', 'hr', 'hr_attendance', 'resource'],
 'data': ['security/truder_security.xml',
          'security/ir.model.access.csv',
          'data/ir_cron_data.xml',
          'views/truder_config_views.xml',
          'views/truder_branch_views.xml',
          'views/truder_shift_views.xml',
          'views/truder_leave_views.xml',
          'views/truder_excuse_views.xml',
          'views/truder_finance_ops_views.xml',
          'views/hr_employee_And_attendance_views.xml',
          'views/truder_enterprise_engines_views.xml',
          'views/truder_menus.xml'],
 'images': ['static/description/banner.png'],
 'installable': True,
 'application': True,
 'auto_install': False}
