# Column totals

## The problem

Write column_totals(table), which returns a list with the sum of each column of a table. The table is a list of rows, and each row is a list of numbers. There is at least one row, and all rows have the same length. column_totals([[1, 2, 3], [4, 5, 6]]) is [5, 7, 9].

## Your code

```python
def column_totals(table):
    totals = [0] * len(table[0])
    for row in table:
        for place in range(len(row)):
            totals[place] += row[place]
    return totals
```
