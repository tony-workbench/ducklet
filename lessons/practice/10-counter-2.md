# Track battery drain

## The problem

Write make_battery(), which returns a function representing a battery starting at 100 percent. Each time the returned function is called, it uses 10 percent and returns the remaining battery level. For example, after use = make_battery(), calling use() returns 90.

## Your code

```python
def make_battery():
    charge = 100
    def drain():
        nonlocal charge
        charge -= 10
        return charge
    return drain
```
