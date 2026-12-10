def format_cents(cents):
    sign = '-' if cents < 0 else ''
    whole, rest = divmod(abs(cents), 100)
    return f'{sign}${whole}.{rest:02d}'
