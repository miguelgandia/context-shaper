import sys
sys.path.insert(0, 'src')
import click
from click.utils import visible_length
assert visible_length(click.style('ab', fg='red', bold=True)) == 2
assert visible_length('abc') == 3
assert visible_length('') == 0
print('ok')
