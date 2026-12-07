# Airport Gate Sign

## The problem

Write a function gate_sign(code) that takes a gate code string, removes any leading or trailing spaces, turns it into uppercase, and returns "Gate <code> is open". For example, gate_sign("  b12 ") returns "Gate B12 is open".

## Your code

```python
def gate_sign(code):
    clean_code = code.strip().upper()
    return f"Gate {clean_code} is open"
```
