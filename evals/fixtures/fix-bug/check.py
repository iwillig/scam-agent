"""Exit 0 only when tiny_module behaves correctly."""

from tiny_module import add

assert add(2, 3) == 5, "add(2, 3) should be 5"
assert add(-1, 1) == 0, "add(-1, 1) should be 0"
print("OK")
