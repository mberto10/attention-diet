# Papers: arXiv and Hugging Face

Both are read by Python, with no account, key or cost.

## arXiv

The [arxiv adapter](../../../sources/arxiv.json) runs searches of the [arXiv API](https://info.arxiv.org/help/api/user-manual.html) and reads the newest papers first. A query uses arXiv's fields and operators: `cat:cs.CL` (category), `ti:`, `abs:`, `au:`, joined by `AND`, `OR`, `ANDNOT`.

```json
"arxiv": {
  "fetch": { "query": ["cat:cs.CL AND abs:agent", "cat:cs.SE AND abs:LLM"], "max": 40 },
  "classify": "ai-industry",
  "keep": { "top": 5 }
}
```

Several queries run three seconds apart, as arXiv asks. The window (default 2 days) counts from first submission; arXiv announces new papers on weekdays only. The classifier sees title and abstract.

## Hugging Face daily papers

The [huggingface-papers adapter](../../../sources/huggingface-papers.json) reads the papers the community puts on [huggingface.co/papers](https://huggingface.co/papers), one request per day of the window. The value is the minimum of upvotes; the most upvoted come first.

```json
"hf-papers": {
  "fetch": { "daily": 20, "max": 15 },
  "classify": "ai-industry",
  "keep": { "top": 3 }
}
```

The classifier sees title and abstract; upvotes, comments and the paper's GitHub stars go along as engagement.
