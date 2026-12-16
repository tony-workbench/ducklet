# Check a guest list

## The problem

Write find_guest(guests, name), which searches an alphabetically sorted list of guest names and returns the position of name, or -1 if the guest is not listed. Compare with the middle name each step instead of scanning from the start. For example, find_guest(['Alice', 'Cara', 'Evan', 'Liam', 'Zoe'], 'Cara') returns 1.

## Your code

```python
def find_guest(guests, name):
    low, high = 0, len(guests) - 1
    while low <= high:
        mid = (low + high) // 2
        if guests[mid] == name:
            return mid
        if guests[mid] < name:
            low = mid + 1
        else:
            high = mid - 1
    return -1
```
