# Highest trail elevation

## The problem

Write peak_elevation(heights), which takes a list of elevations along a hike and returns a new list of the highest elevation reached so far at each step. peak_elevation([120, 95, 140, 130, 160]) is [120, 120, 140, 140, 160]. An empty list gives an empty list.

## Your code

```python
def peak_elevation(heights):
    peaks = []
    highest = None
    for h in heights:
        if highest is None or h > highest:
            highest = h
        peaks.append(highest)
    return peaks
```
