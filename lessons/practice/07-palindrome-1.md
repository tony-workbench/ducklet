# Mirrored License Plate

## The problem

Write is_mirrored_plate(plate), which returns True if the license plate reads the same forwards and backwards after removing spaces and dashes and treating upper and lower case the same, and False otherwise. For example, is_mirrored_plate("AB-12 21ba") returns True.

## Your code

```python
def is_mirrored_plate(plate):
    cleaned = plate.replace(" ", "").replace("-", "").lower()
    left, right = 0, len(cleaned) - 1
    while left < right:
        if cleaned[left] != cleaned[right]:
            return False
        left += 1
        right -= 1
    return True
```
