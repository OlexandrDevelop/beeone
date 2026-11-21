"""Scenarios that fail because of defects of the reports (not fixed in this task): {(report, scenario): the error}.

Each is run as an expected failure: when a report is fixed its scenario passes, the run reports an unexpected
success and the entry is to be removed."""

EXPECTED_FAILURES = {
    ('EP FOP Return', 'default'):
        'AttributeError: report module has no execute()',
    ('EP FOP Return', "group=''"):
        'AttributeError: report module has no execute()',
    ('EP FOP Return', "group='ep_group_1'"):
        'AttributeError: report module has no execute()',
    ('EP FOP Return', "group='ep_group_2'"):
        'AttributeError: report module has no execute()',
    ('EP FOP Return', "group='ep_group_3_3pct'"):
        'AttributeError: report module has no execute()',
    ('EP FOP Return', "group='ep_group_3_5pct'"):
        'AttributeError: report module has no execute()',
    ('EP FOP Return', 'organization=second organization'):
        'AttributeError: report module has no execute()',
    ('EP FOP Return', "report_type='correcting'"):
        'AttributeError: report module has no execute()',
    ('EP FOP Return', "report_type='new_original'"):
        'AttributeError: report module has no execute()',
    ('EP FOP Return', "report_type='original'"):
        'AttributeError: report module has no execute()',
    ('EP LLC Return', 'default'):
        'AttributeError: report module has no execute()',
    ('EP LLC Return', 'organization=second organization'):
        'AttributeError: report module has no execute()',
    ('EP LLC Return', "report_type='correcting'"):
        'AttributeError: report module has no execute()',
    ('EP LLC Return', "report_type='new_original'"):
        'AttributeError: report module has no execute()',
    ('EP LLC Return', "report_type='original'"):
        'AttributeError: report module has no execute()',
    ('Property Income Return', 'default'):
        'AttributeError: report module has no execute()',
    ('Property Income Return', 'organization=second organization'):
        'AttributeError: report module has no execute()',
    ('Property Income Return', "report_type='correcting'"):
        'AttributeError: report module has no execute()',
    ('Property Income Return', "report_type='new_original'"):
        'AttributeError: report module has no execute()',
    ('Property Income Return', "report_type='original'"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', 'default'):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "kind='Certificates'"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "kind='Payments'"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "kind='Reports'"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', 'organizations=second organization'):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', 'pending_only=0'):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', 'pending_only=1'):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "status=''"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "status='accepted'"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "status='checked'"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "status='draft'"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "status='filled'"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "status='not_created'"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "status='outdated'"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "status='rejected'"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "status='sent'"):
        'AttributeError: report module has no execute()',
    ('Reporting Calendar', "status='signed'"):
        'AttributeError: report module has no execute()',
    ('Retail Fiscal Report', 'default'):
        'AttributeError: report module has no execute()',
    ('Retail Fiscal Report', 'only_differences=0'):
        'AttributeError: report module has no execute()',
    ('Retail Fiscal Report', 'only_differences=1'):
        'AttributeError: report module has no execute()',
    ('Retail Fiscal Report', 'organization=second organization'):
        'AttributeError: report module has no execute()',
}
