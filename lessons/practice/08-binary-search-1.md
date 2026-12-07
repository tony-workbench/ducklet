# Locate a race bib

## The problem

Write find_runner(bibs, bib_number), which takes a sorted list of race bib numbers and returns the index of bib_number, or -1 if it is not in the list. Check the middle element each time to cut the search in half. For example, find_runner([12, 25, 38, 44, 59], 44) returns 3.

## Your code

```python
def find_runner(bibs, bib_number):
    low, high = 0, len(bibs) - 1
    while low <= high:
        mid = (low + high) // 2
        if bibs[mid] == bib_number:
            return mid
        if bibs[mid] < bib_number:
            low = mid + 1
        else:
            high = mid - 1
    return -1
```
