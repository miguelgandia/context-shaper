import sys
sys.path.insert(0, 'src')
import click
from click import ParameterSource
from click.core import ParameterSource as P
assert ParameterSource is P
print('ok')
