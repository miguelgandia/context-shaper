import sys
sys.path.insert(0, 'src')
from click.formatting import HelpFormatter
f = HelpFormatter(width=20)
f.write_rule()
assert f.getvalue() == '-' * 20 + '\n', repr(f.getvalue())
g = HelpFormatter(width=20)
g.indent()
g.write_rule('=')
v = g.getvalue()
assert v.endswith('\n') and v.strip() == '=' * 18, repr(v)
print('ok')
