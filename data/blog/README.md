# Blog corpus

Source posts are in `posts/`. The generated files come from those posts:

```
python3 tools/blog_corpus.py
```

## Files

- `all-posts.md` — all four posts for reading, frontmatter stripped, title as an
  H1, images and code blocks intact.
- `blog-body.txt` — body text only. One paragraph per block, blank line between
  paragraphs. Headings, fenced code, images, image credits, link syntax, list
  markers, and alert markers are removed.
- `index.json` — metadata and counts derived from the files.

## Index fields

- `words` — body words, the same text as `blog-body.txt`.
- `paragraphs` — non-empty body paragraphs. Paragraphs follow source line
  breaks, which is how these posts were written.
- `code_words` — words inside fenced code blocks.
- `headings` / `lowercase_headings` — heading count and how many start
  lowercase.

## Counts

4 posts, 5,219 prose words, 159 paragraphs, 5,819 words total including code
and image credits. Mean 32.8 prose words per paragraph.
