# Count Unexpected Sensor Codes

## The problem

Write count_outliers(readings, normal), where readings and normal are strings of single-letter sensor codes. The function returns how many codes in readings do not appear in normal, ignoring case. For example, count_outliers("AbCxa", "ab") returns 2.

## Your code

```python
def count_outliers(readings, normal):
    outliers = 0
    normal_lower = normal.lower()
    for code in readings.lower():
        if code not in normal_lower:
            outliers += 1
    return outliers
```
