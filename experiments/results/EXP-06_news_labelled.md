# EXP-06 news branch: labelled

Generated 2026-12-12T17:45:32Z by `py -3.12 -m ml.evaluation.news_branch labelled`. Protocol: experiments/PROTOCOL.md §4.

Dataset: zeroshot/twitter-financial-news-sentiment, sent_valid.csv (MIT), 2388 texts, sha256 `31ea8274c98b5221`. Model: ProsusAI/finBERT (local weights).

Accuracy **0.7274**, macro-F1 **0.6686** (95 % bootstrap 0.647 to 0.691). Always answering "neutral": accuracy 0.6558, macro-F1 0.2640.

| Class | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| positive | 0.6092 | 0.5874 | 0.5981 | 475 |
| negative | 0.5029 | 0.7550 | 0.6037 | 347 |
| neutral | 0.8488 | 0.7637 | 0.8040 | 1566 |

Tweets differ from the news sentences FinBERT was fine-tuned on; their labels describe market direction (bearish/bullish), which is close to but not the same as sentiment.
