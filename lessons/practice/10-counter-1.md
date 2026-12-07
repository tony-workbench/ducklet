# Turn the pages

## The problem

Write make_page_turner(start), which takes a starting page number and returns a function. Each time the returned function is called, it moves forward by 1 page and returns the new page number. For example, after turn = make_page_turner(10), calling turn() returns 11.

## Your code

```python
def make_page_turner(start):
    page = start
    def next_page():
        nonlocal page
        page += 1
        return page
    return next_page
```
