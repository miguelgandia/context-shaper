import sys
sys.path.insert(0, 'src')
from click.core import ParameterSource as P
assert P.COMMANDLINE.from_user() and P.ENVIRONMENT.from_user() and P.PROMPT.from_user()
assert not P.DEFAULT.from_user() and not P.DEFAULT_MAP.from_user()
print('ok')
