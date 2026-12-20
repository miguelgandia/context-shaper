import sys
sys.path.insert(0, 'src')
from click.types import Choice
assert Choice(['Red', 'red', 'Blue']).matches('red') == ['red']
assert Choice(['Red', 'red', 'Blue'], case_sensitive=False).matches('RED') == ['Red', 'red']
assert Choice(['Red']).matches('green') == []
print('ok')
