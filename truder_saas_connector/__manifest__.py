# -*- coding: utf-8 -*-
{'name': 'Truder SaaS Enterprise ERP Connector (Employee 360 & Camera Biometrics)',
 'summary': 'Employee 360, 2-Way Org Hierarchy, Loans, Asset & Financial Custody, Tasks, Leaves & '
            'Camera Biometrics',
 'description': 'Truder SaaS Official Enterprise ERP Connector\n'
                '=============================================\n'
                'Bi-directional cloud integration between Odoo ERP (15.0 - 19.0) and Truder SaaS '
                'smart mobile HR & attendance apps (iOS, Android, Huawei).\n'
                '\n'
                'Key Features:\n'
                '- Camera Selfie Biometrics (Check-in & Check-out Photo Verification) + Google '
                'Maps GPS Geofencing\n'
                '- Employee 360 Workspace inside hr.employee (Smart Buttons & Dedicated Tabs)\n'
                '- Strict Policy Separation: Daily Leaves (in Days) vs. Hourly Permissions & Punch '
                'Excuses (in Hours)\n'
                '- Employee Loans, Financial Advances, Asset/Cash Custody, Assigned Tasks & 2-Way '
                'Org Hierarchy\n'
                '- Zero-Trust Dual-Credential Authentication (Access Key + HMAC-SHA256 Signature) '
                '& Automated Cron Sync\n'
                '\n'
                'Note: Free connector module. Requires an active subscription account at '
                'https://trudersaas.com.\n'
                'Support: support@trudersaas.com | https://trudersaas.com\n',
 'author': 'Truder Technologies LLC',
 'website': 'https://trudersaas.com',
 'category': 'Human Resources/Attendances',
 'version': '15.0.2.9.3',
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
 'images': ['static/description/banner.png',
            'static/description/hero_architecture.png',
            'static/description/feature_biometrics.png',
            'static/description/feature_emp360.png',
            'static/description/feature_leaves_security.png'],
 'installable': True,
 'application': True,
 'auto_install': False}
