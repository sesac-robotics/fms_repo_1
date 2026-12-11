"""The staff website may read fleet status, never issue vehicle commands."""

_REVIEW = r'/api/admin/demo/scenarios'
_RUN = _REVIEW + r'/runs/[0-9a-fA-F-]{36}'

BROWSER_ROUTES = (
    ('GET', _REVIEW + r'(/history)?'),
    ('GET', _RUN),
    ('POST', _REVIEW + r'/(runs|history/reset)'),
    ('POST', _RUN + r'/(reset|steps/[A-Z_]{1,48})'),
    ('GET', r'/api/auth/(me|google/config)'),
    (
        'POST',
        r'/api/auth/(login|logout|register/admin|google|google/link|desktop/(authorize|token|login))',
    ),
    ('GET', r'/api/operations'),
    ('GET', r'/api/(admin/)?menu'),
    ('PUT', r'/api/admin/menu/[a-zA-Z0-9_-]{1,64}'),
    ('GET', r'/api/admin/members/page'),
    ('PUT', r'/api/admin/members/[0-9]{1,18}/(approval|google-operator)'),
    (
        'GET',
        r'/api/operations/(requests|trip-history|events|commands|audit|test-history)',
    ),
    ('GET', r'/api/operations/requests/[0-9]{1,18}/route'),
)
